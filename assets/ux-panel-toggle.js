/*
 * Sbalitelný panel nastavení mise (assets/ux-panel-toggle.js).
 *
 * Dash generuje rozvržení dynamicky v prohlížeči, proto skript počká na
 * vyrenderování prvku #mission-panel a obalí jeho obsah hlavičkou,
 * kterou lze panel jedním kliknutím sbalit (úspora místa na menších displejích).
 */
(function () {
  "use strict";

  function initPanelToggle() {
    // Cílíme přímo na #mission-panel, aby se neovlivnily lokální panely v záložce Astrofág.
    var panel = document.getElementById("mission-panel");
    if (!panel || panel.dataset.uxInit) return;
    panel.dataset.uxInit = "1";

    // Hlavička pro rozbalení / sbalení panelu.
    var toggle = document.createElement("div");
    toggle.className = "panel-toggle";
    toggle.innerHTML = '<span class="panel-toggle-icon open">&#9656;</span>' +
      '<span class="panel-toggle-title">&#9881;&#65039; Nastavení mise</span>' +
      '<span class="panel-toggle-subtitle">Scénář, trasa, zrychlení, palivo</span>';

    // Přesuneme stávající ovládací prvky do sbalitelného kontejneru.
    var body = document.createElement("div");
    body.className = "panel-body";
    while (panel.firstChild) { body.appendChild(panel.firstChild); }
    panel.appendChild(toggle);
    panel.appendChild(body);

    var open = true;
    toggle.addEventListener("click", function () {
      open = !open;
      var icon = toggle.querySelector(".panel-toggle-icon");
      if (open) {
        body.classList.remove("collapsed");
        icon.classList.add("open");
        toggle.querySelector(".panel-toggle-subtitle").textContent =
          "Scénář, trasa, zrychlení, palivo";
      } else {
        body.classList.add("collapsed");
        icon.classList.remove("open");
        var sc = document.getElementById("scenario");
        var scText = sc ? (sc.value || "") : "";
        toggle.querySelector(".panel-toggle-subtitle").textContent =
          scText ? ("Scénář: " + scText) : "Klikněte pro zobrazení parametrů";
      }
    });
  }

  // Krátké opakování (max. 10 s), dokud React/Dash nevyrenderuje #mission-panel.
  var attempts = 0;
  var timer = setInterval(function () {
    initPanelToggle();
    if (document.getElementById("mission-panel") || ++attempts > 40) {
      clearInterval(timer);
    }
  }, 250);

  document.addEventListener("DOMContentLoaded", initPanelToggle);
})();
