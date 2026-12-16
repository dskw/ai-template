(function () {
  var base = location.href.replace(/[?#].*$/, "").replace(/[^/]*$/, "");
  window.$docsify = window.$docsify || {};
  window.$docsify.plugins = (window.$docsify.plugins || []).concat(function wikiAssetLinks(hook) {
    hook.afterEach(function (html) {
      var article = document.createElement("template");
      article.innerHTML = html;
      var page = location.hash.slice(2).split("?")[0];
      function resolve(link) {
        return new URL(link.replace(/^\//, ""), link.startsWith("/") ? base : new URL(page, base));
      }
      article.content.querySelectorAll("img[src]").forEach(function (image) {
        var src = image.getAttribute("data-origin") || image.getAttribute("src");
        if (!/^(?:[\w+.-]+:|\/\/)/.test(src)) image.src = resolve(src).href;
      });
      article.content.querySelectorAll("a[href]:not(.anchor)").forEach(function (a) {
        var link = a.getAttribute("href");
        if (/^(?:[\w+.-]+:|\/\/)/.test(link)) return;
        var route = link.startsWith("#/");
        var url = resolve(route ? link.slice(1) : link);
        var path = decodeURIComponent(url.pathname.slice(new URL(base).pathname.length));
        if (/\.[^/]+$/.test(path) && !path.endsWith(".md") && !(path + ".md" in window.WIKI_PAGES)) {
          a.href = url.href;
        } else if (!route) {
          a.href = "#/" + url.href.slice(base.length).replace(/\.md(?=[?#]|$)/, "").replace("#", "?id=");
        }
      });
      return article.innerHTML;
    });
  });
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

  window.$docsify.plugins = window.$docsify.plugins.concat(function (hook) {
    hook.doneEach(function () {
      shown = route();
      requestAnimationFrame(scroll);
      scrollAfterDiagrams();
    });
  });

  if (location.protocol !== "file:" || !window.WIKI_PAGES) return;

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
})();
