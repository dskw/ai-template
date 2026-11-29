(function () {
  if (location.protocol !== "file:" || !window.WIKI_PAGES) return;
  var base = location.href.replace(/[?#].*$/, "").replace(/[^/]*$/, "");

  function Offline() {
    this.listeners = {};
    this.readyState = 0;
    this.status = 0;
    this.response = "";
  }
  Offline.prototype.open = function (method, url) {
    this.url = url;
  };
  Offline.prototype.setRequestHeader = function () {};
  Offline.prototype.getResponseHeader = function () {
    return null;
  };
  Offline.prototype.abort = function () {};
  Offline.prototype.addEventListener = function (name, handler) {
    (this.listeners[name] = this.listeners[name] || []).push(handler);
  };
  Offline.prototype.send = function () {
    var self = this;
    var path = decodeURIComponent(new URL(this.url, base).href.slice(base.length)).replace(/[?#].*$/, "");
    var page = window.WIKI_PAGES[path];
    setTimeout(function () {
      self.readyState = 4;
      self.status = page === undefined ? 404 : 200;
      self.response = self.responseText = page || "";
      ["load", "loadend"].forEach(function (name) {
        (self.listeners[name] || []).forEach(function (handler) {
          handler({ target: self });
        });
      });
    }, 0);
  };
  window.XMLHttpRequest = Offline;

  var shown = null;
  var watcher = null;

  function route() {
    return location.hash.replace(/\?.*$/, "");
  }

  function scroll() {
    var match = /[?&]id=([^&]*)/.exec(location.hash);
    var heading = match && document.getElementById(decodeURIComponent(match[1]));
    if (heading) heading.scrollIntoView();
  }

  function scrollAfterDiagrams() {
    if (watcher) watcher.disconnect();
    var hash = location.hash;
    var content = document.querySelector(".markdown-section");
    function pending() {
      return Array.prototype.some.call(content.querySelectorAll("div.mermaid"), function (diagram) {
        return !diagram.querySelector("svg");
      });
    }
    if (!content || !pending()) return;
    watcher = new MutationObserver(function () {
      if (pending()) return;
      watcher.disconnect();
      if (location.hash === hash) scroll();
    });
    watcher.observe(content, { childList: true, subtree: true });
    var current = watcher;
    setTimeout(function () {
      current.disconnect();
    }, 5000);
  }

  window.addEventListener("hashchange", function () {
    if (route() === shown) scroll();
  });

  window.$docsify = window.$docsify || {};
  window.$docsify.plugins = (window.$docsify.plugins || []).concat(function (hook) {
    hook.doneEach(function () {
      shown = route();
      scroll();
      scrollAfterDiagrams();
    });
  });
})();
