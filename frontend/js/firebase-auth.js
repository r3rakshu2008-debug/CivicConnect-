(function () {
  let authPromise;

  function loadScript(source) {
    return new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${source}"]`);
      if (existing) {
        if (existing.dataset.loaded === "true") return resolve();
        existing.addEventListener("load", resolve, { once: true });
        existing.addEventListener("error", reject, { once: true });
        return;
      }
      const script = document.createElement("script");
      script.src = source;
      script.onload = () => {
        script.dataset.loaded = "true";
        resolve();
      };
      script.onerror = () => reject(new Error("Firebase Authentication library did not load"));
      document.head.appendChild(script);
    });
  }

  async function getAuth() {
    if (authPromise) return authPromise;
    authPromise = (async () => {
      const response = await fetch("/api/firebase-config");
      const result = await response.json();
      if (!result.configured) {
        throw new Error("Firebase Authentication is not configured. Add the Firebase web config to the server environment.");
      }
      if (!window.firebase) {
        await loadScript("https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js");
        await loadScript("https://www.gstatic.com/firebasejs/10.14.1/firebase-auth-compat.js");
      }
      if (!firebase.apps.length) firebase.initializeApp(result.config);
      return firebase.auth();
    })();
    return authPromise;
  }

  window.CivicFirebase = { getAuth };
})();
