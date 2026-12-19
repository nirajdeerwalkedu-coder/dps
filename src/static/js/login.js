const $ = (id) => document.getElementById(id);

for (const link of document.querySelectorAll("[data-swap]")) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    $("login-form").classList.toggle("hidden");
    $("signup-form").classList.toggle("hidden");
    $("message").classList.add("hidden");
  });
}

for (const [id, url] of [["login-form", "/api/login"], ["signup-form", "/api/signup"]]) {
  $(id).addEventListener("submit", async (event) => {
    event.preventDefault();
    let error = "Could not reach the server. Please try again.";
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(new FormData($(id)))),
      });
      const result = await response.json();
      if (result.ok) return location.assign("/");
      error = result.error;
    } catch (problem) {
      // keep the message above
    }
    $("message").textContent = error;
    $("message").classList.remove("hidden");
  });
}
