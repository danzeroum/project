"""ADR-033 — o exportador de evidência do projeto morde onde deve.

Cada teste é uma linha da tabela de classificação do ADR-033 (seção 2), ou uma propriedade da saída:
nada vira `passed` por omissão; a saída é determinística, íntegra (hash do ADR-009 do common-controls),
amarrada ao commit e sem conteúdo dos arquivos.
"""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

import pytest
import yaml

COMMIT = "a" * 40
QUANDO = "2026-12-02T10:00:00Z"

# Os 12 pares exigidos pelo consumidor (controls/*.yaml do common-controls, main 2a71365, 02/12/2026).
CONTRATO = {
    ("privacy/ropa.yaml", "ropa_approved_schema"), ("privacy/legal-basis-opinion.yaml", "legal_basis_opinion_schema"),
    ("privacy/consent-notice.yaml", "consent_notice_approved_schema"),
    ("privacy/retention-schedule.yaml", "retention_schedule_schema"),
    ("security/key-management-policy.yaml", "key_policy_schema"), ("security/access-review.yaml", "access_review_schema"),
    ("privacy/dpa-register.yaml", "dpa_signed_register_schema"),
    ("privacy/international-transfer-basis.yaml", "transfer_basis_schema"),
    ("privacy/data-subject-procedure.yaml", "dsr_procedure_schema"),
    ("ai/impact-assessment.yaml", "ai_impact_assessment_schema"), ("ai/ai-use-policy.yaml", "ai_use_policy_schema"),
    ("security/dependencies.yaml", "dependency_inventory_schema"),
}
CHAVES_ITEM = {"artifact", "validator", "status", "reason", "collected_at", "source_sha256"}


@pytest.fixture
def exportar(monkeypatch):
    def _run(root: Path, extra: list[str] | None = None) -> tuple[int, dict | None]:
        monkeypatch.setenv("HARNESS_REPO_ROOT", str(root))
        import harness_lib
        importlib.reload(harness_lib)
        import audit_lgpd
        importlib.reload(audit_lgpd)
        import export_project_evidence as ex
        importlib.reload(ex)
        out = "harness/reports/pe-teste.json"
        code = ex.main(["--commit", COMMIT, "--collected-at", QUANDO, "--output", out, "--quiet"] + (extra or []))
        p = root / out
        return code, (json.loads(p.read_text(encoding="utf-8")) if code == 0 else None)
    return _run


def item(doc: dict, artifact: str) -> dict:
    return next(i for i in doc["project_evidence"] if i["artifact"] == artifact)


def editar_yaml(root: Path, rel: str, fn) -> None:
    p = root / rel
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


# ------------------------------------------------------------------ o mapa é o contrato
def test_mapa_cobre_exatamente_os_12_artefatos_do_consumidor(repo_copy):
    mapa = yaml.safe_load((repo_copy / "harness/evidence/project-evidence-map.yaml").read_text(encoding="utf-8"))
    assert {(a["artifact"], a["validator"]) for a in mapa["artifacts"]} == CONTRATO


# ------------------------------------------------------------------ o molde hoje
def test_molde_so_comprova_o_inventario_de_dependencias(repo_copy, exportar):
    code, doc = exportar(repo_copy)
    assert code == 0
    st = {i["artifact"]: i["status"] for i in doc["project_evidence"]}
    assert st.pop("security/dependencies.yaml") == "passed"
    assert set(st.values()) == {"not_assessed"}, st
    assert all(i.get("reason") for i in doc["project_evidence"] if i["status"] != "passed")


# ------------------------------------------------------------------ linhas da tabela (ADR-033 §2)
def test_fonte_ausente_nao_vira_passed(repo_copy, exportar):
    (repo_copy / "security/dependencies.yaml").unlink()
    _, doc = exportar(repo_copy)
    i = item(doc, "security/dependencies.yaml")
    assert i["status"] == "not_assessed" and "não existe" in i["reason"]
    assert "source_sha256" not in i


def test_fonte_fora_do_schema_e_failed_sem_vazar_valor(repo_copy, exportar):
    marcador = "VALOR-DO-CAMPO-QUE-NAO-PODE-SAIR"
    editar_yaml(repo_copy, "security/dependencies.yaml",
                lambda d: d["dependencies"][0].update(pin_kind=marcador))
    _, doc = exportar(repo_copy)
    i = item(doc, "security/dependencies.yaml")
    assert i["status"] == "failed"
    assert "dependencies/0" in i["reason"]
    assert marcador not in json.dumps(doc, ensure_ascii=False)


def test_parecer_vencido_e_not_assessed(repo_copy, exportar):
    # Fora de escopo deixa de valer (controller passa a existir) — sobra só o frescor para decidir.
    editar_yaml(repo_copy, "governance/data-inventory.yaml", lambda d: d["controller"].update(role="controller"))
    _, doc = exportar(repo_copy)
    i = item(doc, "privacy/legal-basis-opinion.yaml")
    assert i["status"] == "not_assessed" and "scope_fingerprint" in i["reason"]


def test_fora_de_escopo_vem_da_declaracao_do_inventario(repo_copy, exportar):
    _, doc = exportar(repo_copy)
    assert "controller.role: none" in item(doc, "privacy/ropa.yaml")["reason"]


def test_implementacao_declarada_sem_registro_nunca_e_passed(repo_copy, exportar):
    """Mutação: alguém declara implementation no mapa para 'ropa_approved_schema' sem escrever o validador."""
    def mut(d):
        e = next(a for a in d["artifacts"] if a["artifact"] == "security/access-review.yaml")
        e.update(sources=["security/dependencies.yaml"], implementation="access_review_schema")
    editar_yaml(repo_copy, "harness/evidence/project-evidence-map.yaml", mut)
    _, doc = exportar(repo_copy)
    i = item(doc, "security/access-review.yaml")
    assert i["status"] == "not_assessed" and "não implementado" in i["reason"]


def test_implementacao_com_nome_diferente_do_contrato_nao_e_passed(repo_copy, exportar):
    """Mutação: o mapa aponta um validador implementado, mas com nome diferente do exigido (wrong_validator lá)."""
    def mut(d):
        e = next(a for a in d["artifacts"] if a["artifact"] == "security/access-review.yaml")
        e.update(sources=["security/dependencies.yaml"], implementation="dependency_inventory_schema")
    editar_yaml(repo_copy, "harness/evidence/project-evidence-map.yaml", mut)
    _, doc = exportar(repo_copy)
    assert item(doc, "security/access-review.yaml")["status"] == "not_assessed"


def test_mapa_fora_do_schema_nao_exporta(repo_copy, exportar):
    editar_yaml(repo_copy, "harness/evidence/project-evidence-map.yaml",
                lambda d: d["artifacts"][0].update(scope_rule="qualquer"))
    code, doc = exportar(repo_copy)
    assert code == 2 and doc is None


# ------------------------------------------------------------------ propriedades da saída
def test_deterministico_e_amarrado_ao_commit(repo_copy, exportar):
    _, a = exportar(repo_copy)
    _, b = exportar(repo_copy)
    assert a == b
    assert a["subject"] == {"repository": "danzeroum/project", "commit": COMMIT}
    assert a["schema_version"] == "project-evidence/v0.1"
    assert {i["collected_at"] for i in a["project_evidence"]} == {QUANDO}


def test_sem_commit_nao_ha_evidencia(repo_copy, exportar):
    code, _ = exportar(repo_copy, ["--commit", "nao-e-um-sha"])
    assert code == 2


def test_hash_canonico_e_o_do_adr_009_e_reage_a_adulteracao(repo_copy, exportar):
    _, doc = exportar(repo_copy)
    sem = json.loads(json.dumps(doc))
    sem["integrity"] = {}
    esperado = "sha256:" + hashlib.sha256(json.dumps(sem, sort_keys=True, separators=(",", ":"),
                                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    assert doc["integrity"]["canonical_hash"] == esperado
    sem["project_evidence"][0]["status"] = "passed"
    adulterado = "sha256:" + hashlib.sha256(json.dumps(sem, sort_keys=True, separators=(",", ":"),
                                                       ensure_ascii=False).encode()).hexdigest()
    assert adulterado != esperado


def test_saida_so_tem_metadados(repo_copy, exportar):
    _, doc = exportar(repo_copy)
    assert set(doc) == {"schema_version", "subject", "project_evidence", "integrity"}
    for i in doc["project_evidence"]:
        assert set(i) <= CHAVES_ITEM, set(i) - CHAVES_ITEM


def test_source_sha256_muda_com_a_fonte(repo_copy, exportar):
    _, a = exportar(repo_copy)
    p = repo_copy / "security/dependencies.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "\n# comentário novo\n", encoding="utf-8")
    _, b = exportar(repo_copy)
    assert item(a, "security/dependencies.yaml")["source_sha256"] != item(b, "security/dependencies.yaml")["source_sha256"]
