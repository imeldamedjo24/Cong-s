// Affiche le champ justificatif seulement pour les types qui l'exigent.
const choixType = document.getElementById("type");
const champ = document.getElementById("champ-justificatif");
const fichier = document.getElementById("justificatif");

function majJustificatif() {
  const exige = choixType.selectedOptions[0].dataset.justificatif === "1";
  champ.hidden = !exige;
  fichier.required = exige;
}

choixType.addEventListener("change", majJustificatif);
majJustificatif();
