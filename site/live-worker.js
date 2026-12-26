"use strict";
importScripts("live-math.js");
self.onmessage = ({ data }) => {
  try { self.postMessage({ simulation: simuliere(data) }); }
  catch (e) { self.postMessage({ error: String(e.message || e) }); }
};
