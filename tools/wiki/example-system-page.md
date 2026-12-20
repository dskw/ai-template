# Locker reservations

## What it does

A courier who wants to leave a parcel asks for a [reservation](../start/glossary.md), and the service sets aside
one free [compartment](../start/glossary.md) that is large enough. After the drop, the recipient gets a
[pickup code](../start/glossary.md) by text message and opens the same door at the
[locker bank](../start/glossary.md). If nobody comes within the [hold time](../start/glossary.md), the parcel
expires and goes back to the courier. A recipient who types a wrong code too often gets locked out for a while.

## How it works

```mermaid
sequenceDiagram
    participant C as Courier app
    participant S as Reservation service
    participant D as Store
    participant K as Locker bank
    participant R as Recipient
    C->>S: reserve a compartment of one size
    S->>D: claim the smallest free compartment that fits
    S-->>C: compartment number
    C->>K: drop the parcel and close the door
    K->>S: door closed
    S-->>R: pickup code by text message
    R->>K: type the code
    K->>S: check the code
    S->>K: open the door
    S->>D: mark the reservation collected
```

*The service claims a door for the courier, then trusts the locker bank to report what happened at the door.*

### Reserving a compartment

```mermaid
sequenceDiagram
    participant C as Courier app
    participant S as ReservationService
    participant D as ReservationStore
    C->>S: reserve_compartment(bank, size)
    S->>S: pick_compartment, smallest first
    S->>D: insert an active Reservation
    alt unique constraint hit
        D-->>S: conflict, try the next candidate
    else inserted
        D-->>S: Reservation in state Reserved
    end
    S-->>C: compartment number
```

*Two couriers can race for one door, and the store lets exactly one of them win.*

`reserve_compartment` asks `pick_compartment` for the smallest free compartment whose `CompartmentSize` fits. The
smallest fit comes first because a small parcel in a large door would leave the next large parcel without a place.
The bank would then look full while doors stand empty.

The claim is one insert of an active `Reservation`, and a unique constraint allows one active reservation per
compartment. The loser of a race gets a conflict and the service tries the next candidate. Without the constraint,
two couriers would walk to one door.

### States and expiry

```mermaid
stateDiagram-v2
    [*] --> Reserved
    Reserved --> Stocked: door closed after the drop
    Reserved --> Cancelled: RESERVE_WINDOW over
    Stocked --> Collected: right code
    Stocked --> Expired: HOLD_TIME over
    Collected --> [*]
    Cancelled --> [*]
    Expired --> [*]: courier takes the parcel back
```

*A reservation ends in one of three ways, and only Stocked can lead to a pickup.*

| State | Time limit | Compartment is |
| --- | --- | --- |
| Reserved | `RESERVE_WINDOW` (30 min) | Blocked for this courier |
| Stocked | `HOLD_TIME` (72 h) | Blocked, parcel inside |
| Collected, Cancelled | none | Free again |
| Expired | none | Blocked until the courier removes the parcel |

`RESERVE_WINDOW` limits the courier, so a courier who never arrives cannot block a door for long. `HOLD_TIME` starts
when the door closes and not at the reservation, so a late courier never shortens the time of the recipient.

`ExpirySweeper` runs every `SWEEP_INTERVAL` (60 s) and is the only code that moves a reservation to Cancelled or
Expired. Each move depends on the state the sweeper read, so a pickup in the same second wins and nothing changes.
An expiry up to one minute late is fine, because nobody waits for it.

### Checking the pickup code

```mermaid
sequenceDiagram
    participant R as Recipient
    participant K as Locker bank
    participant S as ReservationService
    R->>K: type six digits
    K->>S: check_code(reservation, digits)
    alt locked out
        S-->>K: refused until a time
    else wrong code
        S-->>K: refused, one more failed try
    else right code
        S->>K: open_door
        K-->>S: door opened
        S->>S: state Collected
    end
```

*A wrong code costs one try, and a right code counts only once the door has really opened.*

The code has `PICKUP_CODE_LENGTH` (6 digits) and comes from a secure random generator. The store keeps only a hash,
so a stolen copy of the database cannot open a door. After `MAX_CODE_TRIES` (5 tries) the service locks the
reservation for `LOCKOUT_TIME` (15 min), because six digits are only one million codes. The counter belongs to the
reservation and not to a person, since the keypad cannot know who types.

The service sets Collected only after `DoorDriver` reports an open door. A jammed door therefore leaves the
reservation Stocked, and the recipient can try again.

### Who owns what

```mermaid
flowchart LR
    A[Courier app and keypad] -->|requests| S[ReservationService]
    S -->|transitions| D[(ReservationStore)]
    W[ExpirySweeper] -->|expiry moves| D
    K[DoorDriver] -->|door events| S
    S -->|open_door| K
```

*Requests flow in through the service, but the store alone changes a reservation and the driver alone knows the door.*

| Value | Writer | Why |
| --- | --- | --- |
| Reservation state | `ReservationStore` only | Each move is one conditional update, so two callers never both win. |
| Failed tries and lockout end | `check_code` in `codes.py` | One place counts, so no other path can reset the count. |
| Door open or closed | `DoorDriver` only | The hardware is the truth, and the service never guesses that a door is shut. |
| Compartment free or busy | Nobody, derived | The service reads it from active reservations, so no second flag can drift. |

### Worked example: a courier leaves a medium parcel

1. A courier at bank B-12 asks for a medium compartment. `pick_compartment` returns door 14, the smallest free
   medium door.
2. The store inserts an active `Reservation` for door 14 in state Reserved, and the courier app shows "door 14".
3. The courier closes door 14 on the parcel. `DoorDriver` reports it, and the reservation moves to Stocked with the
   72 h hold time starting now.
4. The service creates a six digit code, stores its hash and sends the code by text message.
5. Two days later the recipient types the code. `check_code` accepts it and the service sends `open_door`.
6. `DoorDriver` reports an open door, so the reservation moves to Collected and door 14 is free again.

## Invariants

- At most one active reservation exists per compartment. If two do, two couriers arrive at one door and one parcel
  finds no place.
- Only `ReservationStore` changes a reservation state, and only from the state it expects. With a second writer, the
  sweeper and a pickup can both win, and a parcel counts as expired and collected.
- The pickup code is never stored or logged in clear. If it is, anyone who reads a log or a backup can open a door.
- The service sets Collected only after the door has opened. Earlier, a jammed door leaves the recipient with a
  parcel that the system calls handed over.
- `HOLD_TIME` starts at the closed door and never at the reservation. Otherwise a slow courier shortens the time of
  the recipient.

## Where the code is

| Role | Path |
| --- | --- |
| Reserve, check code, open door | `services/lockers/src/reservations/service.py` |
| `Reservation` record, transitions, unique constraint | `services/lockers/src/reservations/store.py` |
| Choice of the smallest fitting compartment | `services/lockers/src/reservations/picker.py` |
| Code creation, hash, `check_code` | `services/lockers/src/reservations/codes.py` |
| `ExpirySweeper` | `services/lockers/src/reservations/sweeper.py` |
| Constants with units | `services/lockers/src/reservations/config.py` |
| `DoorDriver` | `services/lockers/src/hardware/door_driver.py` |
| Tests for picker and race | `services/lockers/tests/reservations/test_picker.py`, `test_claim_race.py` |
| Tests for states and expiry | `services/lockers/tests/reservations/test_states.py`, `test_sweeper.py` |
| Tests for codes and lockout | `services/lockers/tests/reservations/test_codes.py`, `test_lockout.py` |

## How to change or extend it

**Change a time limit.** Edit `HOLD_TIME`, `RESERVE_WINDOW` or `LOCKOUT_TIME` in `config.py`. The tests
`test_states.py` and `test_lockout.py` hold these numbers too, so change them in the same commit and run both.

**Add a compartment size.** Add the value to `CompartmentSize` in `store.py` and give `pick_compartment` its order in
`picker.py`. `test_picker.py` must pass, with a case where the new size comes before a larger one.

## Gotchas

- A conflict from the unique constraint is not an error. `reserve_compartment` retries on it by design, so a test
  that expects an exception on a double claim sees none.
- A reservation can sit in Expired while its compartment stays blocked. The door frees only when the courier removes
  the parcel, so a bank can look full with doors that hold only expired parcels.
- `ExpirySweeper` acts up to `SWEEP_INTERVAL` late. A test that waits for the exact end of `HOLD_TIME` fails, so it
  must advance the clock past the next sweep.
