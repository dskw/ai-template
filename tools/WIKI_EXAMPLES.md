# Developer wiki examples

These miniature projects use paper exercises. Each Python block also runs in a Python 3 prompt.
Start with the guide alone. At each change, predict both outcomes before checking the source.

## Signal game

The original guide says "Run the direct and preview checks. Both pass."
A D2401 finding follows. The reader cannot tell when Preview starts the clock. They change the board animation to give players more time.
The animation never sets the deadline.

### Initial brief and guide

The gameplay developer asks why the same board gives different reaction times.
Keep timing in the Play group. Use the round clock in [Game source](#game-source) as the authority.
Compare the countdown at board entry. Use a test profile and capture each route separately with the clock visible.

Learn [when the clock starts](#when-the-clock-starts), [change the trigger](#change-the-trigger) or [diagnose a short turn](#short-turn).

### When the clock starts

A player wants time to choose a tile. Direct opens the board immediately.
Preview opens a hint first. The round clock starts on selection for both routes, so each second in the hint costs one second of play.
The board displays the balance. A redraw cannot restart the clock.

### First change

Add a countdown to the hint. Keep the start rule.
Show a hint still with the countdown beside the title. Give it alternative text such as "Hint with three seconds left before the turn ends".
In a five-second round, wait two seconds in Preview. Predict three seconds at board entry and five with Direct.

### Second change

Replace the opening explanation after Preview gains a protected reading interval.

A player can now read the hint without losing a full two seconds.
Preview starts the clock on dismissal or after one second, whichever comes first.
Direct still starts on selection. A late dismissal spends only the time beyond the protected second.
The round clock owns this rule. The board and hint read the same deadline.
See [Change the trigger](#change-the-trigger) for the exercise.

| Seconds since selection | Direct | Preview |
|---|---|---|
| 0 | Board, countdown starts | Hint, clock waiting |
| 1 | Board, four left | Hint, countdown starts |
| 2 | Board, three left | Board opens, four left |

Compare board entry across separate rounds. Direct shows five at entry. Preview shows four after the two-second hint.
The old caption still predicts three. Its path passes, but the caption teaches the wrong trigger.
Replace the caption and refresh the capture together.

### Change the trigger

In the round clock, change the protected interval from zero to one second. Keep units in seconds.
Use the same start for the hint and board. Keep deadlines of active rounds.
Try a fresh five-second round with a two-second preview. Compare against Direct and the [timeline](#second-change).
Try dismissal after half a second too. The full five seconds remain.

### Short turn

If the hint countdown starts immediately, check the build for the old trigger. Use the build with the protected interval.
If the countdown waits one second, check how long the hint stayed open. Dismiss it sooner.
In both cases dismiss within half a second and confirm five seconds at board entry.

### Game source

The round clock returns the balance at entry for a five-second round. Direct has zero hint duration.

```python
def round_clock(hint_seconds, protection):
    start = min(hint_seconds, protection)
    return max(0, 5 - (hint_seconds - start))

for protection in (0, 1):
    print([round_clock(delay, protection) for delay in (0, 2, 0.5)])
```

### Figure declaration

For an approved capture, include the conditions and cue in the caption too.
In optional `docs/wiki/figures.json`, paths start at the wiki root.
Separate folders with `/`. Omit `./` and trailing slashes.
Use an article folder such as `assets/screens`, never the viewer folder `assets` itself.
Use `.avif`, `.bmp`, `.gif`, `.jpeg`, `.jpg`, `.png`, `.svg` or `.webp`.
Each entry in `captures` needs all four strings and an article reference.
Only list article folders in `directories` for unused image warnings. Exclude viewer resources. Either key can stand alone.

```json
{
  "directories": ["figures"],
  "captures": {
    "figures/preview.png": {
      "revision": "play-2",
      "display": "1280 by 820, default scale",
      "prerequisites": "Test profile, five-second round, dismiss after two seconds",
      "cue": "Board opens with four seconds left"
    }
  }
}
```

## Receipt service

### Initial brief and guide

An integration developer asks whether a second submission creates another receipt.
Keep the existing Requests group and its text examples. The [receipt store](#service-source) owns the response. No screen capture helps here.

Learn [why a retry returns the same receipt](#retry), [change the key](#change-the-key) or [recover a lost reply](#lost-reply).

### Retry

A client submits order A twice with key K after losing the first response.
The store saves the receipt before replying. A matching key returns that receipt.
A new key creates another receipt, even for A. Clients must retain the key through a timeout.

### First change to the service

Add a response field to the explanation and the reference. The lookup rule stays the same.

| Response field | Meaning |
|---|---|
| receipt | Identifier of the stored result |
| created | True only for the request that made the receipt |

For a first submission and retry, expect the same identifier with true then false.

### Second change to the service

Replace the matching rule in [Retry](#retry). The store now matches both account and key.
Account Blue can retry K. Account Gold must receive its own receipt for K.
Otherwise Gold could see Blue's receipt.

### Change the key

Change the store lookup and write together to use account and key.
Assign existing receipts to their original accounts before enabling the new lookup. Stop migration for unknown owners.
Keep the client key stable. Follow [First submission](#first-submission) to verify both outcomes.

### First submission

Start with an empty store. Submit A as Blue with K. Keep the receipt number.
Repeat the request. The number stays the same and created becomes false.
Submit as Gold with K. Expect a new number and true. Check the [service source](#service-source).

### Lost reply

Check the account and key in the request record.
If both match, retry with those values. Confirm the original number and false if the first write succeeded.
If either differs, restore the original pair before retrying. Reconcile any extra receipt against the order.

### Service source

Use fictional accounts only. The first call of the exercise shows why the old lookup fails across accounts.

```python
def exercise(scoped):
    store = {}
    for account in ("Blue", "Blue", "Gold"):
        key = (account, "K") if scoped else "K"
        created = key not in store
        print(store.setdefault(key, len(store) + 1), created)

exercise(False)
exercise(True)
```

## Upgrade exercise

Keep the local brief, authored guides, captures and viewer under version control.
After a setup upgrade, compare them with the previous revision. Expect no changes.
Follow each overview link again. The diagnostic pages answer recovery questions without repeating the explanations.
