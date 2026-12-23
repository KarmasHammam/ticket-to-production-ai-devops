"""Explicitly seed the two demo tasks. Never run this from the listener."""

import httpx

from .boards import ROOT, load_pat

TASKS = {
    "Déploiement de l'application Inventaire": (
        "Bonjour, nous souhaitons déployer l'application Inventaire pour notre équipe "
        "Achats dans la région Italy North. Merci de nous communiquer les URL du "
        "frontend et de l'API après le déploiement."
    ),
    "Nouvelle demande de déploiement Inventaire": (
        "Bonjour, nous souhaitons disposer d'une instance de l'application Inventaire "
        "pour notre équipe Achats. Merci de procéder au déploiement."
    ),
}


def seed(client: httpx.Client):
    # Search all states to avoid recreating a previously closed demonstration.
    for title, description in TASKS.items():
        escaped = title.replace("'", "''")
        query = (
            "SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = @project "
            f"AND [System.WorkItemType] = 'Task' AND [System.Title] = '{escaped}'"
        )
        response = client.post("wiql?api-version=7.1", json={"query": query})
        existing = response.raise_for_status().json()["workItems"]
        if existing:
            print("Déjà présent", [item["id"] for item in existing])
            continue
        patch = [
            {"op": "add", "path": "/fields/System." + key, "value": value}
            for key, value in {"Title": title, "Description": description}.items()
        ]
        # No automatic retry: a timeout may hide a successful creation.
        response = client.post(
            "workitems/$Task?api-version=7.1",
            headers={"Content-Type": "application/json-patch+json"},
            json=patch,
        )
        print("Créé", response.raise_for_status().json()["id"])


if __name__ == "__main__":
    try:
        with httpx.Client(
            base_url=ROOT,
            auth=("", load_pat()),
            trust_env=False,
            headers={"X-TFS-FedAuthRedirect": "Suppress", "Accept": "application/json"},
            timeout=15,
        ) as client:
            seed(client)
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Azure Boards · {exc.request.url.path} · HTTP {exc.response.status_code}"
        ) from None
    except (httpx.HTTPError, ValueError, KeyError):
        raise SystemExit(
            "Résultat incertain. Vérifier Boards avant toute reprise."
        ) from None
