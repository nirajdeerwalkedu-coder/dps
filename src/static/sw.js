/* Service worker: shows alerts sent by the Python server, even when the website is closed. */
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : {};
  event.waitUntil(self.registration.showNotification(data.title || "Flood alert", {
    body: data.body || "",
    requireInteraction: true,   // stays on screen until dismissed
    vibrate: [400, 200, 400, 200, 400],
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow("/"));
});
