// Set the theme before the first paint so a dark-theme visitor sees no light
// flash. index.html loads this as a blocking script, before the app. Keep the
// storage key and rule in step with src/lib/theme.ts.
(function () {
  var saved = null;
  try {
    saved = localStorage.getItem("scribear.theme");
  } catch {
    /* storage blocked */
  }
  var known = saved === "dark" || saved === "light";
  var dark = known ? saved === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
