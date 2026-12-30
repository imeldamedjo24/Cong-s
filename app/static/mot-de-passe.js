// Ajoute un bouton « œil » à chaque champ mot de passe pour afficher ou masquer ce qu'on a tapé.
// Sans JavaScript, les champs restent de simples champs masqués.
(function () {
  var OEIL =
    '<svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  var OEIL_BARRE =
    '<svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M2 12s3.5-7 10-7c2.1 0 3.9.7 5.4 1.7M22 12s-3.5 7-10 7c-2.1 0-3.9-.7-5.4-1.7"/>' +
    '<path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="M3 3l18 18"/></svg>';

  document.querySelectorAll('input[type="password"]').forEach(function (champ) {
    var bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "oeil";
    bouton.setAttribute("aria-pressed", "false");
    bouton.setAttribute("aria-label", "Afficher le mot de passe");
    bouton.innerHTML = OEIL;
    bouton.addEventListener("click", function () {
      var visible = champ.type === "password";
      champ.type = visible ? "text" : "password";
      bouton.setAttribute("aria-pressed", visible ? "true" : "false");
      bouton.setAttribute("aria-label", visible ? "Masquer le mot de passe" : "Afficher le mot de passe");
      bouton.innerHTML = visible ? OEIL_BARRE : OEIL;
      champ.focus();
    });
    champ.insertAdjacentElement("afterend", bouton);
  });

  // Par sécurité, on remasque les mots de passe avant l'envoi du formulaire
  // (le navigateur ne doit pas proposer de les mémoriser comme du texte ordinaire).
  document.querySelectorAll("form").forEach(function (formulaire) {
    formulaire.addEventListener("submit", function () {
      formulaire.querySelectorAll("button.oeil").forEach(function (bouton) {
        var champ = bouton.previousElementSibling;
        if (champ && champ.tagName === "INPUT") champ.type = "password";
      });
    });
  });
})();
