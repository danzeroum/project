"""A referência do produtor é uma coisa só (CP-051, ADR-032).

Estas mordidas amarram o *assurance lock* aos fixtures: o estado e o adapter_source_commit
declarados na matriz são os dos fixtures, o hash canônico de cada fixture é o do produtor real
(ADR-002 do common-controls, que o adapter segue desde a v0.22.1), e a classificação
de cada fixture é exatamente a que a matriz declara. Nenhum fixture é aceitável em produção ou CI
estrito; o lugar dele é fixture/preparação — ou nenhum, se for local, sem SHA ou de source
divergente.

Reconciliação pós-merge (Sprint 6.2): a PR #2 foi mergeada (main 443da92…, source f19e593…).
Reconciliação de 02/12/2026 (CP-052): o produtor avançou até a v0.22.0 (main e source 0c300e7…) e os
fixtures foram regenerados pelo adapter real; o estado continua merged_unreleased — merge no main não é release publicado, e released exige metadados.
Reconciliação da CP-053 (02/12/2026): v0.24.0 (main e suite_commit b5ed2a6…). A v0.22.1 corrigiu o adapter: o
hash canônico passou ao ADR-002 e o suite_commit passou a vir do contexto, não do commit do alvo.

A matriz é a autoridade de estado; estes testes são o elo que impede a matriz e os fixtures de
divergirem sem ninguém notar.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent.parent
MATRIZ = REPO / "harness/suite-contract/evidence-bundle/compatibility-matrix.yaml"
FIXTURES = REPO / "harness/suite-contract/evidence-bundle/fixtures"

COMMIT_MAIN = "b5ed2a67b82c8a24f3764006b7ac1572a3314240"
SOURCE_ADAPTER = "b5ed2a67b82c8a24f3764006b7ac1572a3314240"
# Desde a CP-052 main e source coincidem (o suite_commit vem do contexto: o commit da suíte instalada); a mutação "commit divergente" precisa de um SHA que de fato
# diverge — o adapter anterior (f19e593…, CP-051). Usar COMMIT_MAIN aqui faria a mordida não morder.
SOURCE_ANTERIOR = "f19e593257b8480e7822795ba49a36f284963371"


# ── utilidades ────────────────────────────────────────────────────────────────────────────────

def matriz() -> dict:
    return yaml.safe_load(MATRIZ.read_text(encoding="utf-8"))


def situacoes() -> dict[str, dict]:
    return {s["id"]: s for s in matriz()["assurance_lock"]["situations"]}


def referencia() -> dict:
    return matriz()["assurance_lock"]["candidate_reference"]


def bundle(nome: str) -> dict:
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))["evidence_bundle"]


def hash_canonico(d: dict) -> str:
    """Hash canônico do contrato (ADR-002 do common-controls), o mesmo do adapter desde a v0.22.1.

    Sobre o DOCUMENTO {"evidence_bundle": ...}, removendo SÓ integrity.canonical_hash; JSON UTF-8 com
    chaves ordenadas, separadores compactos, ensure_ascii=False e allow_nan=False."""
    interno = json.loads(json.dumps(d))
    if isinstance(interno.get("integrity"), dict):
        interno["integrity"].pop("canonical_hash", None)
    canonical = json.dumps({"evidence_bundle": interno}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def classificar(b: dict) -> str:
    """Classifica um bundle como a matriz classifica — a fronteira em uma função."""
    if b["producer"].get("local_execution"):
        return situacoes()["SIT-LOCAL-EXEC"]["expected"]
    if not b["producer"].get("suite_commit"):
        return situacoes()["SIT-NO-COMMIT-SHA"]["expected"]
    if b["producer"]["suite_commit"] != referencia()["adapter_source_commit"]:
        return situacoes()["SIT-ADAPTER-COMMIT-MISMATCH"]["expected"]
    return situacoes()["SIT-MERGED-UNRELEASED-FIXTURE"]["expected"]


# ── o elo matriz ↔ fixture ───────────────────────────────────────────────────────────────────

def test_matriz_declara_a_referencia_do_produtor():
    """A matriz trava o produtor: mergeado no main, SEM release, e a fonte do adapter."""
    ref = referencia()
    assert ref["repository"] == "danzeroum/pse-suite"
    assert ref["branch"] == "main"
    assert ref["commit"] == COMMIT_MAIN
    assert ref["adapter_source_commit"] == SOURCE_ADAPTER
    assert ref["state"] == "merged_unreleased"
    assert ref["release_eligible"] is False


def test_produtor_nao_e_released_ainda():
    """Merge no main não é release: o estado é merged_unreleased, nunca released (sem tag,
    manifesto ou pin, released seria uma promessa)."""
    assert referencia()["state"] != "released"


def test_o_fecho_de_situacoes_e_completo_e_fechado():
    """11 situações, ids únicos — o vocabulário de expected/scope é o do contrato."""
    ss = situacoes()
    assert len(ss) == 11
    assert len({s["id"] for s in matriz()["assurance_lock"]["situations"]}) == 11
    for s in ss.values():
        assert s["expected"] in {
            "blocked", "accepted_in_fixture_only", "not_assessed",
            "not_satisfied", "release_eligible_false"}
        assert s["scope"] in {"strict_ci", "production", "fixture_preparation"}


def test_o_commit_do_fixture_e_o_adapter_source_commit():
    """candidate-valid.json é DO adapter mergeado — source b5ed2a6…, o SHA que a matriz declara
    como adapter_source_commit (M39)."""
    b = bundle("candidate-valid.json")
    assert b["producer"]["suite_commit"] == SOURCE_ADAPTER
    assert b["producer"]["suite_commit"] == referencia()["adapter_source_commit"]


@pytest.mark.parametrize("nome", [
    "candidate-valid.json", "candidate-local.json", "candidate-no-commit.json",
])
def test_hash_canonico_de_cada_fixture_confere(nome: str):
    """Integridade não é decorativa: o hash declarado é o da serialização canônica do dict."""
    b = bundle(nome)
    assert b["integrity"]["canonical_hash"] == hash_canonico(b), nome


def test_candidato_estrito_e_aceito_somente_em_fixture():
    """O único bundle aceito é o do adapter mergeado, e só como fixture/preparação."""
    b = bundle("candidate-valid.json")
    assert classificar(b) == "accepted_in_fixture_only"
    s = situacoes()["SIT-MERGED-UNRELEASED-FIXTURE"]
    assert s["expected"] == "accepted_in_fixture_only"
    assert s["scope"] == "fixture_preparation"


def test_candidato_local_e_bloqueado_no_ci_estrito():
    """local_execution: true é acusado — evidência local não entra em CI estrito."""
    b = bundle("candidate-local.json")
    assert b["producer"]["local_execution"] is True
    assert classificar(b) == "blocked"
    assert situacoes()["SIT-LOCAL-EXEC"]["scope"] == "strict_ci"


def test_candidato_sem_sha_e_bloqueado():
    """Proveniência sem SHA verificável não é proveniência — blocked, sem exceção."""
    b = bundle("candidate-no-commit.json")
    assert "suite_commit" not in b["producer"]
    assert classificar(b) == "blocked"
    assert situacoes()["SIT-NO-COMMIT-SHA"]["scope"] == "strict_ci"


def test_merged_unreleased_nao_e_fonte_de_producao():
    """M37 — mergeado sem release é blocked em produção E como fonte no CI estrito."""
    assert situacoes()["SIT-MERGED-UNRELEASED-PROD"]["expected"] == "blocked"
    assert situacoes()["SIT-MERGED-UNRELEASED-PROD"]["scope"] == "production"
    assert situacoes()["SIT-MERGED-UNRELEASED-CI"]["expected"] == "blocked"
    assert situacoes()["SIT-MERGED-UNRELEASED-CI"]["scope"] == "strict_ci"


def test_merged_unreleased_aceito_somente_em_fixture():
    """O lugar do produtor mergeado sem release é fixture/preparação, e só."""
    s = situacoes()["SIT-MERGED-UNRELEASED-FIXTURE"]
    assert s["expected"] == "accepted_in_fixture_only"
    assert s["scope"] == "fixture_preparation"


def test_released_exige_metadados_verificaveis():
    """M38 — released só é expresso com tag/version/manifest/hash (bloco release exigido)."""
    import jsonschema
    schema = json.loads(
        (REPO / "harness/schemas/evidence-reference.schema.json").read_text(encoding="utf-8"))

    base = dict(referencia())
    base["state"] = "released"
    base["release_eligible"] = True
    sem_release = dict(base)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(sem_release)

    com_release_incompleto = dict(base)
    com_release_incompleto["release"] = {"tag": "v0.4.0", "version": "0.4.0"}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(com_release_incompleto)

    com_release_completo = dict(base)
    com_release_completo["release"] = {
        "tag": "v0.4.0", "version": "0.4.0", "commit": COMMIT_MAIN,
        "manifest": "harness/releases/v0.4.0.manifest.json",
        "artifact_hash": "sha256:" + "0" * 64,
    }
    jsonschema.Draft202012Validator(schema).validate(com_release_completo)


def test_source_commit_divergente_e_bloqueado():
    """M39 — bundle que não saiu do adapter mergeado não é evidência do produtor declarado."""
    b = bundle("candidate-valid.json")
    b["producer"]["suite_commit"] = SOURCE_ANTERIOR
    assert classificar(b) == "blocked"
    assert situacoes()["SIT-ADAPTER-COMMIT-MISMATCH"]["scope"] == "strict_ci"


def test_ctrl_dep_001_permanece_nao_satisfeito():
    """M40 — CTRL-DEP-001 não é satisfeito por evidência de produtor não releaseado."""
    s = situacoes()["SIT-CTRL-DEP-001"]
    assert s["expected"] == "not_satisfied"
    assert s["scope"] == "strict_ci"


def test_nenhum_fixture_aponta_para_main_ou_latest():
    """Proibição por forma: a palavra main/latest não existe nos fixtures."""
    for nome in ("candidate-valid.json", "candidate-local.json", "candidate-no-commit.json"):
        texto = (FIXTURES / nome).read_text(encoding="utf-8")
        assert re.search(r"(main|latest)", texto) is None, nome


def test_nenhum_fixture_contem_url_de_repositorio():
    """A referência é org/repo, nunca URL — molde genérico (ADR-008-A5)."""
    for nome in ("candidate-valid.json", "candidate-local.json", "candidate-no-commit.json"):
        texto = (FIXTURES / nome).read_text(encoding="utf-8")
        assert re.search(r"github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", texto) is None, nome


# ── integridade reage a adulteração ──────────────────────────────────────────────────────────

def test_hash_reage_a_commit_trocado(tmp_path: Path):
    """Trocar o suite_commit muda o hash canônico — o elo com a matriz se rompe."""
    b = bundle("candidate-valid.json")
    b["producer"]["suite_commit"] = SOURCE_ANTERIOR
    assert b["integrity"]["canonical_hash"] != hash_canonico(b)


def test_hash_reage_a_assertion_trocada(tmp_path: Path):
    """Trocar um dado de assertion muda o hash — o fixture é um dado assinado, não um texto."""
    b = bundle("candidate-valid.json")
    b["assertions"][0]["executed_at"] = "2099-01-01T00:00:00Z"
    assert b["integrity"]["canonical_hash"] != hash_canonico(b)


def test_matriz_bloqueia_bundle_em_producao():
    """A matriz diz o que nenhum teste deveria precisar provar: produção não aceita evidência de
    produtor não releaseado."""
    s = situacoes()["SIT-MERGED-UNRELEASED-PROD"]
    assert s["expected"] == "blocked"
    assert s["scope"] == "production"