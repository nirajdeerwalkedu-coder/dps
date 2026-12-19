/* Sign up, sign in and profile page. All checks happen on the Python server. */
const $ = (id) => document.getElementById(id);

function say(text) {
  $("message").textContent = text;
  $("message").classList.toggle("hidden", !text);
  if (text) window.scrollTo(0, 0);
}

async function call(url, method = "GET", body) {
  try {
    const response = await fetch(url, {
      method,
      cache: "no-store",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await response.json();
    if (result.ok) return result;
    say(result.error);
  } catch (error) {
    say("Could not reach the server. Please try again.");
  }
  return null;
}

function show(result) {
  const user = result && result.user;
  $("signed-out").classList.toggle("hidden", !!user);
  $("signed-in").classList.toggle("hidden", !user);
  if (!user) return;
  $("welcome").textContent = "Welcome, " + user.name;
  $("member-since").textContent = "@" + user.username + " · member since " + user.created;
  for (const name of ["name", "email", "area"]) {
    $("profile-form").elements[name].value = user[name];
  }
}

function onSubmit(id, url, method, done) {
  $(id).addEventListener("submit", async (event) => {
    event.preventDefault();
    say("");
    const result = await call(url, method, Object.fromEntries(new FormData($(id))));
    if (!result) return;
    $(id).reset();
    await done(result);
  });
}

const refresh = async () => show(await call("/api/me"));

onSubmit("login-form", "/api/login", "POST", show);
onSubmit("signup-form", "/api/signup", "POST", show);
onSubmit("profile-form", "/api/account", "POST", async () => { await refresh(); say("Saved."); });
onSubmit("delete-form", "/api/account", "DELETE", async () => { await refresh(); say("Your account was deleted."); });
$("btn-logout").addEventListener("click", async () => {
  await call("/api/logout", "POST");
  say("");
  refresh();
});

refresh();
