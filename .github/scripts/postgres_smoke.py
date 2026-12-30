"""Arranca la app contra PostgreSQL: migraciones, siembra de la demo, lectura pública y el flujo
del dueño (importar, sesión QA con evidencia y defecto, borrar).

Se ejecuta dos veces en CI: la segunda comprueba que migrar y sembrar sean idempotentes.
"""

import os
import time

from fastapi.testclient import TestClient

from app.main import app

CSV = "Summary,Description,Acceptance criteria\nUna,Como usuario quiero algo para algo,Veo algo\n"


def ok(response):
    assert response.is_success, f"{response.request.url}: {response.status_code} {response.text}"
    return response.json() if response.content else None


def owner_flow(client: TestClient) -> None:
    api = "/api/v1"
    credentials = {"email": os.environ["OWNER_EMAIL"], "password": os.environ["OWNER_PASSWORD"]}
    ok(client.post(f"{api}/auth/login", json=credentials))
    project = f"{api}/projects/" + ok(client.post(f"{api}/projects", json={"name": "CI"}))["id"]

    # PostgreSQL rechaza el carácter NUL: es un dato no válido, no un error del servidor.
    nul = client.post(f"{api}/projects", json={"name": "a\x00b"})
    assert nul.status_code == 422, nul.text

    job = ok(client.post(f"{project}/import-jobs", files={"file": ("jira.csv", CSV)}))
    deadline = time.monotonic() + 30
    while job["status"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.2)
        job = ok(client.get(f"{api}/import-jobs/{job['id']}"))
    assert job["status"] == "succeeded", job

    story = f"{api}/stories/" + ok(client.get(f"{project}/stories"))[0]["id"]
    case = {"title": "Caso", "technique": "scenario", "steps": ["Abrir"], "expected_result": "Veo"}
    ok(client.post(f"{story}/test-cases", json={**case, "criterion_index": 1}))
    environment = {"environment_name": "QA", "environment_url": "https://qa.example.com"}
    session = ok(client.post(f"{story}/qa-sessions", json=environment))
    execution = f"{api}/executions/{session['executions'][0]['id']}"
    ok(client.patch(execution, json={"result": "failed"}))
    ok(client.post(f"{execution}/evidences", json={"type": "note", "text": "Nota"}))
    image = {"file": ("a.png", b"\x89PNG\r\n\x1a\n")}
    ok(client.post(f"{execution}/evidences/image", files=image))
    ok(client.post(f"{execution}/defect-draft", json={"use_ai": False}))
    closing = {"recommendation": "reject"}
    ok(client.post(f"{api}/qa-sessions/{session['id']}:close", json=closing))
    ok(client.get(f"{project}/metrics"))
    ok(client.delete(project))


with TestClient(app) as client:
    assert client.get("/api/v1/health").status_code == 200
    projects = client.get("/api/v1/projects").json()
    assert [p["is_demo"] for p in projects] == [True], projects
    stories = client.get(f"/api/v1/projects/{projects[0]['id']}/stories").json()
    assert stories and all(s["latest_analysis"] for s in stories)
    metrics = client.get(f"/api/v1/projects/{projects[0]['id']}/metrics")
    assert metrics.status_code == 200, metrics.text
    owner_flow(client)
print("PostgreSQL OK:", len(stories), "historias de la demo")
