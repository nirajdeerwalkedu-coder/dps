/* Service worker: shows alerts sent by the Python server, even when the website is closed. */
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : {};
  event.waitUntil(self.registration.showNotification(data.title || "Flood alert", {
    body: data.body || "",
    requireInteraction: true,   // stays on screen until dismissed
    tag: "flood-alert",
    renotify: true,             // buzz again for every new alert
    vibrate: [800, 200, 800, 200, 800, 200, 800],
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow("/"));
});
