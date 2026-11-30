"""Deploy exactly the artifact emitted by this attempt through the GitHub Pages API."""
import datetime as dt
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request


def request(url, token, payload=None, *, method=None):
    req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None, method=method,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response) if response.status != 204 else None


def retry(read, attempts=6, sleep=time.sleep):
    for attempt in range(attempts):
        try:
            result = read()
            if result is not None:
                return result
        except urllib.error.HTTPError as exc:
            if exc.code not in {404, 429, 500, 502, 503, 504}:
                raise
        except (TimeoutError, urllib.error.URLError):
            pass
        if attempt + 1 < attempts:
            sleep(min(20, 2 ** attempt))
    raise RuntimeError("GitHub resource did not become available within the retry window")


def verified_artifact(api, artifact_id, run_id, name, sleep=time.sleep):
    def read():
        artifact = api(f"/actions/artifacts/{artifact_id}")
        if (artifact["id"] != artifact_id or artifact["name"] != name
                or artifact["workflow_run"]["id"] != run_id):
            raise RuntimeError("Artifact identity does not match this build attempt")
        if artifact["expired"] or artifact["size_in_bytes"] <= 0:
            raise RuntimeError("Artifact is expired or empty; rebuild the saved edition")
        return artifact
    return retry(read, sleep=sleep)


def deploy(api, artifact_id, revision, oidc_token, sleep=time.sleep):
    try:
        deployment = api("/pages/deployments", {
            "artifact_id": artifact_id, "pages_build_version": revision, "oidc_token": oidc_token,
            "environment": "github-pages",
        })
        deployment_id = deployment.get("id") or revision
    except (TimeoutError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.HTTPError) and exc.code not in {409, 500, 502, 503, 504}:
            raise
        # A POST can succeed even when its response is lost. Read status by SHA.
        # Public verification still has to match this exact build attempt.
        deployment_id = revision
    def completed():
        status = api(f"/pages/deployments/{deployment_id}")["status"]
        if status == "succeed":
            return status
        if status in {"deployment_failed", "deployment_content_failed", "deployment_lost", "deployment_cancelled", "failed", "cancelled"}:
            raise RuntimeError(f"Pages deployment ended with status {status}")
        return None
    return retry(completed, attempts=16, sleep=sleep)


def main():
    base = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"]
    def api(path, payload=None):
        return request(base + path, os.environ["GH_TOKEN"], payload)
    try:
        configuration = api("/pages")
        print("Pages configuration:", json.dumps({key: configuration.get(key) for key in
              ("build_type", "cname", "https_enforced", "public")}))
    except OSError as error:
        print(f"Pages settings read unavailable: {getattr(error, 'code', type(error).__name__)}")
    artifact_id = int(os.environ["PAGES_ARTIFACT_ID"])
    run_id = int(os.environ["GITHUB_RUN_ID"])
    verified_artifact(api, artifact_id, run_id, os.environ["PAGES_ARTIFACT_NAME"])
    oidc_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    oidc = retry(lambda: request(oidc_url, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]))["value"]
    deploy(api, artifact_id, os.environ["GITHUB_SHA"], oidc)
    checked = dt.datetime.now(dt.timezone.utc).isoformat()
    print(f"Pages accepted artifact {artifact_id} and reported success at {checked}")
    Path("generated-drafts").mkdir(exist_ok=True)
    Path("generated-drafts/deployment.json").write_text(json.dumps({"deployed_at": checked, "artifact_id": artifact_id}) + "\n")


if __name__ == "__main__":
    main()
