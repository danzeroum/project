#!/usr/bin/env python3
"""Exportador da evidência organizacional do projeto (ADR-033) → project-evidence/v0.1.

Lê o mapa declarativo harness/evidence/project-evidence-map.yaml, avalia cada artefato exigido pelo
common-controls e emite o documento que `ci/oscal_assessment_results.py --project-evidence` de lá
aceita (schema project-evidence/v0.1, ADR-009 de lá).

Classificação — fail-closed, nesta ordem (a primeira que casar decide):
  1. sem fonte no projeto, ou fonte ausente ............... not_assessed
  2. parecer vencido (scope_fingerprint ≠ estado atual) .... not_assessed
  3. fora de escopo declarado (controller.role: none) ...... not_assessed
  4. sem implementação do validador neste projeto ......... not_assessed
  5. validador implementado: reprova → failed; aprova → passed
Nada vira `passed` por omissão.

Proteção de dados por desenho: a saída carrega SÓ caminho, validador, status, motivo de um
vocabulário fechado (MOTIVOS), data e sha256 das fontes. Nenhum valor de campo, nenhuma mensagem de
erro de schema com conteúdo — `failed` diz só o CAMINHO do campo que reprovou.

Determinismo: `collected_at` é a data do commit do sujeito (não o relógio); a saída é ordenada; a
mesma árvore no mesmo commit gera os mesmos bytes.

Uso:
  python ci/export_project_evidence.py --commit <sha40> --collected-at 2026-12-02T10:00:00Z \\
      [--repository danzeroum/project] [--output harness/reports/project-evidence.json]
Sem --commit/--collected-at, lê do git (HEAD) ou de GITHUB_SHA.
Saída: 0 escrito · 2 o exportador não conseguiu exportar (mapa inválido, sem commit).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

from jsonschema import Draft202012Validator

import harness_lib as hl
from harness_lib import HarnessError

MAP = "harness/evidence/project-evidence-map.yaml"
MAP_SCHEMA = "project-evidence-map.schema.json"
DOC_SCHEMA = "project-evidence/v0.1"
INVENTORY = "governance/data-inventory.yaml"
REVIEW = "governance/privacy-review.yaml"
DEFAULT_OUTPUT = "harness/reports/project-evidence.json"

# Vocabulário fechado: o motivo nunca é texto livre vindo de um arquivo.
MOTIVOS = {
    "sem_fonte": "o projeto não tem material para este artefato",
    "fonte_ausente": "fonte declarada no mapa não existe no repositório",
    "parecer_vencido": "julgamento de privacidade não cobre o estado atual (scope_fingerprint divergente)",
    "fora_de_escopo": "projeto declara não tratar dado pessoal (controller.role: none)",
    "nao_implementado": "validador não implementado neste projeto",
}


# ------------------------------------------------------------------ validadores implementados
def _schema_paths(doc, schema_file: str) -> list[str]:
    schema = json.loads((hl.SCHEMAS / schema_file).read_text(encoding="utf-8"))
    errs = Draft202012Validator(schema).iter_errors(doc)
    return sorted({"/".join(map(str, e.absolute_path)) or "(raiz)" for e in errs})


def dependency_inventory_schema(sources: list[str]) -> tuple[str, str | None]:
    """security/dependencies.yaml contra harness/schemas/dependencies.schema.json."""
    caminhos = _schema_paths(hl.read_yaml(sources[0]), "dependencies.schema.json")
    if caminhos:
        return "failed", "fora do schema do projeto em: " + ", ".join(caminhos[:5])
    return "passed", None


REGISTRO = {"dependency_inventory_schema": dependency_inventory_schema}


# ------------------------------------------------------------------ regras
def controller_none() -> bool:
    if not hl.rel_exists(INVENTORY):
        return False
    return ((hl.read_yaml(INVENTORY) or {}).get("controller") or {}).get("role") == "none"


def parecer_atual() -> bool:
    """O scope_fingerprint do parecer cobre o estado atual? (mesmo cálculo do ci/audit_lgpd.py)"""
    import audit_lgpd as al
    from harness_lib import Errors, Findings
    review = (hl.read_yaml(REVIEW) or {}).get("review") or {}
    hits = al.scan_personal_data(al.scan_surface(hl.read_yaml(al.STAGES)), hl.read_yaml(INVENTORY),
                                 Findings(), Errors())
    return review.get("scope_fingerprint") == al.scope_fingerprint(hl.read_yaml(al.PROJECT_YAML), hits)


def sha256_fontes(sources: list[str]) -> str:
    h = hashlib.sha256()
    for rel in sorted(sources):
        h.update(rel.encode("utf-8") + b"\0" + (hl.REPO / rel).read_bytes() + b"\0")
    return "sha256:" + h.hexdigest()


def classificar(entry: dict, ctx: dict) -> tuple[str, str]:
    sources = entry["sources"]
    if not sources:
        return "not_assessed", MOTIVOS["sem_fonte"]
    if any(not hl.rel_exists(s) for s in sources):
        return "not_assessed", MOTIVOS["fonte_ausente"]
    if entry["freshness"] == "privacy_review_fingerprint" and not ctx["parecer_atual"]:
        return "not_assessed", MOTIVOS["parecer_vencido"]
    if entry["scope_rule"] == "controller_none" and ctx["controller_none"]:
        return "not_assessed", MOTIVOS["fora_de_escopo"]
    fn = REGISTRO.get(entry["implementation"] or "")
    if fn is None or entry["implementation"] != entry["validator"]:
        # O nome implementado precisa ser o nome do contrato: implementar 'x' e declarar 'y' é wrong_validator lá.
        return "not_assessed", MOTIVOS["nao_implementado"]
    status, motivo = fn(sources)
    return status, motivo or ""


# ------------------------------------------------------------------ documento
def canonical_hash(doc: dict) -> str:
    """ADR-009 do common-controls: regras do ADR-002 na raiz, removendo só integrity.canonical_hash."""
    d = copy.deepcopy(doc)
    if isinstance(d.get("integrity"), dict):
        d["integrity"].pop("canonical_hash", None)
    payload = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def exportar(repository: str, commit: str, collected_at: str) -> dict:
    mapa = hl.read_yaml(MAP)
    erros = _schema_paths(mapa, MAP_SCHEMA)
    if erros:
        raise HarnessError(f"{MAP} fora do schema em: {', '.join(erros)}")
    usa_parecer = any(e["freshness"] == "privacy_review_fingerprint" for e in mapa["artifacts"])
    ctx = {"controller_none": controller_none(),
           "parecer_atual": parecer_atual() if usa_parecer else True}
    itens = []
    for entry in sorted(mapa["artifacts"], key=lambda e: e["artifact"]):
        status, motivo = classificar(entry, ctx)
        item = {"artifact": entry["artifact"], "validator": entry["validator"], "status": status,
                "collected_at": collected_at}
        if motivo:
            item["reason"] = motivo
        if entry["sources"] and all(hl.rel_exists(s) for s in entry["sources"]):
            item["source_sha256"] = sha256_fontes(entry["sources"])
        itens.append(item)
    doc = {"schema_version": DOC_SCHEMA, "subject": {"repository": repository, "commit": commit},
           "project_evidence": itens, "integrity": {}}
    doc["integrity"]["canonical_hash"] = canonical_hash(doc)
    return doc


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(hl.REPO), *args], capture_output=True, text=True,
                              check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def _utc_z(iso: str) -> str:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Exporta a evidência organizacional do projeto (ADR-033).")
    ap.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", "danzeroum/project"))
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA"))
    ap.add_argument("--collected-at")
    ap.add_argument("--output", default=DEFAULT_OUTPUT)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    commit = a.commit or _git("rev-parse", "HEAD")
    if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit):
        print("✗ export: sem commit do sujeito (--commit, GITHUB_SHA ou git) — sem amarração não há evidência",
              file=sys.stderr)
        return 2
    quando = a.collected_at or _git("show", "-s", "--format=%cI", commit)
    if not quando:
        print("✗ export: sem data (--collected-at ou git)", file=sys.stderr)
        return 2
    try:
        doc = exportar(a.repository, commit, _utc_z(quando))
    except HarnessError as exc:
        print(f"✗ export: {exc}", file=sys.stderr)
        return 2
    out = hl.REPO / a.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    if not a.quiet:
        cont = {}
        for i in doc["project_evidence"]:
            cont[i["status"]] = cont.get(i["status"], 0) + 1
        print(f"✓ evidência de projeto: {len(doc['project_evidence'])} artefato(s) {cont} → {a.output}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(hl.REPO / "ci"))
    sys.exit(main())
