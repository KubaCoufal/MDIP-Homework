"""Pomocný klient pro testování callbacků bez prohlížeče.

Posílá na endpoint ``/_dash-update-component`` stejné požadavky, jaké
posílá prohlížeč, a vrací odpověď jako slovník ``{id_komponenty: {vlastnost: hodnota}}``.
"""

from __future__ import annotations

import json


class DashClient:
    """Volá callbacky aplikace Dash přes testovacího klienta Flasku.

    Args:
        app: Instance ``dash.Dash``.
    """

    def __init__(self, app):
        self.client = app.server.test_client()
        self.deps = self.client.get("/_dash-dependencies").json

    def _find(self, output_contains: str) -> dict:
        # Přednost má callback, jehož výstup přesně odpovídá (ne Patch duplikát).
        matches = sorted((d for d in self.deps if output_contains in d["output"]),
                         key=lambda d: d["output"] != output_contains)
        if not matches:
            raise KeyError(f"Callback s výstupem {output_contains!r} neexistuje.")
        return matches[0]

    def call(self, output_contains: str, values: dict, changed: list[str] | None = None) -> dict:
        """Zavolá callback, jehož výstup obsahuje ``output_contains``.

        Args:
            output_contains: Část řetězce výstupu, např. ``"trajectory-store.data"``.
            values: Hodnoty vstupů a stavů ve tvaru ``{"id.vlastnost": hodnota}``.
            changed: Které vstupy se změnily (``ctx.triggered_id``); výchozí je první vstup.

        Returns:
            ``{"status": kód, "response": {...}}``; kód 204 znamená PreventUpdate.
        """
        dep = self._find(output_contains)

        def pack(items):
            return [{"id": i["id"], "property": i["property"],
                     "value": values.get(f"{i['id']}.{i['property']}")} for i in items]

        multi = dep["output"].startswith("..")
        outputs = [{"id": o.rsplit(".", 1)[0], "property": o.rsplit(".", 1)[1].split("@")[0]}
                   for o in dep["output"].strip(".").split("...")]
        payload = {
            "output": dep["output"],
            # Jeden výstup posílá Dash jako objekt, více výstupů jako seznam.
            "outputs": outputs if multi else outputs[0],
            "inputs": pack(dep["inputs"]),
            "state": pack(dep["state"]),
            "changedPropIds": changed or [f"{dep['inputs'][0]['id']}.{dep['inputs'][0]['property']}"],
        }
        res = self.client.post("/_dash-update-component", data=json.dumps(payload),
                               content_type="application/json")
        body = res.json if res.status_code == 200 else None
        return {"status": res.status_code, "response": (body or {}).get("response", {})}
