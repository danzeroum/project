# ADR-033 — A evidência organizacional do projeto sai por um exportador declarativo, e a PSE Suite é a régua principal

**Status:** accepted · **Data:** 2026-12-02 · **Proposta:** CP-054 (arquitetura) · **Aceito e implementado:** CP-055

> Método: documentação em níveis C4 (Contexto, Contêiner, Componente, Código) com um cenário em
> sequência; atributos de qualidade explícitos; e as duas leis — *toda decisão tem seu preço* e *uma
> decisão só pode ser avaliada no seu contexto* —, por isso cada escolha abaixo traz o preço e a
> alternativa recusada. (Recomendações do e-book *Arquitetura de Software*, Adriano Carezzato.)

## Contexto

O `common-controls` avalia 20 controles comuns. Cada controle exige duas espécies de evidência:

- **técnica** — assertions de uma suíte (hoje, o `evidence-bundle` da pse-suite, já referenciado
  aqui pelo ADR-032 e pela CP-053);
- **organizacional** — artefatos do projeto (`source: project`), entregues ao
  `ci/oscal_assessment_results.py --project-evidence` como `{"project_evidence": [...]}`.

A segunda metade não tem produtor. Hoje, 12 controles pedem 12 artefatos de projeto, cada um com um
**nome de validador** que precisa bater exatamente (se não bater, o estado é `wrong_validator`):

| Artefato exigido (common-controls) | Validador exigido | Controle |
|---|---|---|
| `privacy/ropa.yaml` | `ropa_approved_schema` | CTRL-INV-001 |
| `privacy/legal-basis-opinion.yaml` | `legal_basis_opinion_schema` | CTRL-BAS-001 |
| `privacy/consent-notice.yaml` | `consent_notice_approved_schema` | CTRL-CON-001 |
| `privacy/retention-schedule.yaml` | `retention_schedule_schema` | CTRL-RET-001 |
| `security/key-management-policy.yaml` | `key_policy_schema` | CTRL-CRY-001 |
| `security/access-review.yaml` | `access_review_schema` | CTRL-ACC-001 |
| `privacy/dpa-register.yaml` | `dpa_signed_register_schema` | CTRL-TPR-001 |
| `privacy/international-transfer-basis.yaml` | `transfer_basis_schema` | CTRL-XFR-001 |
| `privacy/data-subject-procedure.yaml` | `dsr_procedure_schema` | CTRL-TIT-001 |
| `ai/impact-assessment.yaml` | `ai_impact_assessment_schema` | CTRL-AIE-001 |
| `ai/ai-use-policy.yaml` | `ai_use_policy_schema` | CTRL-AIS-001 |
| `security/dependencies.yaml` | `dependency_inventory_schema` | CTRL-DEP-001 |

Fonte: `controls/*.yaml` do common-controls, `main` `b3db1ed`. O `project` tem material para poucos
deles (`security/dependencies.yaml`, `governance/data-inventory.yaml`,
`governance/privacy-review.yaml`, `governance/risk-register.yaml`, `security/threat-model.yaml`), e
é um **molde**: declara `controller.role: none`, inventário vazio e um parecer com `not_assessed`
explícito. A maioria das respostas honestas, aqui, é "não avaliado".

Três lacunas do **contrato** foram medidas no `common-controls` (`ci/oscal_assessment_results.py`,
`tests/test_oscal_ar.py`):

1. o documento `project_evidence` **não tem schema** — o formato existe só no código e no teste;
2. ele **não é amarrado ao sujeito**: nada impede combinar evidência de projeto de um commit com o
   bundle técnico de outro;
3. `freshness_days` vale só para assertions; artefato de projeto **não envelhece**.

Sobre as suítes: a qa-suite (WebQA) foi a primeira régua deste repositório; a pse-suite foi criada
depois, já pensando neste projeto. **Decisão do dono (02/12/2026): a PSE Suite passa a ser a régua
principal**, e as demais continuam podendo entrar.

## Decisão

### 1. Um exportador **declarativo** do lado do projeto

`ci/export_project_evidence.py` lê os artefatos de governança e emite o documento
`project_evidence`. **O mapa "artefato do projeto → artefato/validador do common-controls" é DADO,
não código**: mora em `harness/evidence/project-evidence-map.yaml` (protected path), no mesmo
espírito do ADR-030 (a régua entra por ficha). Acrescentar um artefato é editar o mapa sob revisão,
não o fiscal.

### 2. Regras de classificação — fail-closed, e nenhuma vira `passed` por omissão

| Situação do artefato | Status emitido | Razão registrada (`reason`) |
|---|---|---|
| sem entrada no mapa, ou arquivo ausente | `not_assessed` | "artefato não existe no projeto" |
| o projeto declara fora de escopo (ex.: `controller.role: none`, item em `not_assessed` do parecer) | `not_assessed` | o motivo declarado, copiado da fonte |
| parecer com `scope_fingerprint` divergente do estado atual | `not_assessed` | "julgamento não cobre o estado atual" (vencido) |
| arquivo existe e **reprova** no schema do projeto | `failed` | erro de schema (caminho do campo, nunca o valor) |
| arquivo existe, valida, mas falta a condição que o nome do validador promete (ex.: `*_approved_*` sem aprovação registrada) | `not_assessed` | "condição do validador não comprovável" |
| arquivo existe, valida e cumpre a condição | `passed` | — |

`expired` não existe no enum do contrato; por isso "vencido" sai como `not_assessed` com motivo, e
**nunca** como `passed`.

### 3. Validadores: **o nome é do contrato, a implementação é do projeto**

O `common-controls` dita o *nome* (`dependency_inventory_schema` …); o projeto implementa o que o
nome promete contra os **seus** schemas (`harness/schemas/*.schema.json`). Um nome sem
implementação aqui não é emitido: o artefato sai `not_assessed`.

### 4. A PSE Suite é a régua principal; outras entram pelo mesmo contrato

- **Técnica:** a pse-suite entra pelo `evidence-bundle` (ADR-032; referência na
  `compatibility-matrix.yaml`). A ficha `harness/suites/privacy-suite.yaml` (hoje `planned`) passa a
  ser **implementada pela pse-suite** — mudança de ficha, pin e entrypoint numa CP própria; é o
  caminho de fecho do `GAP-PRIV-INEXISTENTE`.
- **Outras suítes** (a qa-suite primeiro): entram quando tiverem adapter para o mesmo
  `evidence-bundle` e um `suite-mapping` no common-controls. **Nenhuma linha do exportador muda**
  por suíte: ele só trata a metade organizacional.

### 5. Proteção de dados por desenho

O documento exportado contém **só**: caminho do artefato, status, nome do validador, motivo
categórico, data e `sha256` do conteúdo da fonte. Nunca valor de campo, nome de pessoa, trecho de
texto livre ou mensagem de erro com valor. O fiscal `ci/audit_lgpd.py` passa a varrer também a
saída.

### 6. O que se pede ao `common-controls` (fora deste repositório, por proposta)

**Levado em 02/12/2026:** danzeroum/common-controls#20 (ADR-009 de lá) implementa os três pedidos — schema
`project-evidence/v0.1`, recusa por sujeito/hash diferentes e `freshness_days` para `source: project`. O exportador
daqui já emite exatamente esse formato.

1. um schema para o documento (`project-evidence/v0.1`) com `subject` (repositório, commit,
   `scope_fingerprint`) e `integrity.canonical_hash` pelo ADR-002 de lá;
2. recusar (`blocked`) quando `subject.commit` da evidência de projeto ≠ `subject.commit` do bundle;
3. `freshness_days` também para `source: project`.

Até lá, o exportador **já emite** `subject` e `integrity` num envelope compatível: o consumidor
atual ignora campos que não lê (`project_evidence` é o único que ele usa).

## C4 — nível 1: Contexto

```mermaid
flowchart LR
  dono([Dono do projeto / revisora]) -->|decide e aprova CP| project
  auditor([Auditor / GRC]) -->|lê OSCAL AR| cc
  subgraph project["danzeroum/project (molde de governança)"]
  end
  pse["pse-suite (régua principal)"] -->|evidence-bundle: evidência técnica| cc
  qa["qa-suite e outras (futuro)"] -.->|evidence-bundle, quando tiver adapter| cc
  project -->|project_evidence: evidência organizacional| cc["common-controls (20 controles, perfis ISO/NIST/LGPD/OWASP)"]
  auth["harness-authority (atestado)"] -->|PR de atestado| project
  cc -->|OSCAL Assessment Results| auditor
```

## C4 — nível 2: Contêineres

```mermaid
flowchart TB
  subgraph project["danzeroum/project"]
    gov["governance/*.yaml · security/*.yaml (fonte de verdade)"]
    map["harness/evidence/project-evidence-map.yaml (mapa declarativo)"]
    exp["ci/export_project_evidence.py"]
    sch["harness/schemas/*.schema.json"]
    out[("project-evidence.json (artefato de CI, efêmero)")]
    gov --> exp; map --> exp; sch --> exp; exp --> out
  end
  subgraph pse["pse-suite @ commit fixado"]
    laudo["pse → laudo-pse-1.0"] --> eb["pse evidence-bundle"]
  end
  subgraph cc["common-controls"]
    ar["ci/oscal_assessment_results.py"]
  end
  eb -->|bundle| ar
  out -->|--project-evidence| ar
  ar --> oscal[("OSCAL AR")]
```

## C4 — nível 3: Componentes do exportador

```mermaid
flowchart LR
  L["Leitor de fontes (YAML seguro + sha256 do conteúdo)"] --> V
  M["Mapa declarativo (artefato do projeto → artefato/validador do contrato)"] --> V
  R["Registro de validadores (nome do contrato → função do projeto)"] --> V
  V["Validador (schema do projeto + condição do nome)"] --> C["Classificador (tabela da seção 2, fail-closed)"]
  F["Verificador de frescor (scope_fingerprint vs estado atual)"] --> C
  C --> E["Emissor determinístico (ordenado, hash ADR-002, sem dado pessoal)"]
  E --> G["Guarda LGPD (varredura da saída)"]
```

## C4 — nível 4: Código (contratos)

- **Entrada do mapa** (`project-evidence-map.yaml`): `artifact` (caminho exigido pelo contrato),
  `validator` (nome do contrato), `sources[]` (arquivos do projeto), `scope_rule` (como ler
  "fora de escopo" da fonte), `freshness` (`scope_fingerprint` | nenhum).
- **Registro de validadores**: `dict[str, Callable[[dict], Resultado]]`; `Resultado = (status,
  reason)`. Nome ausente do registro ⇒ `not_assessed`.
- **Saída**: `{"project_evidence": [{"artifact","status","validator","reason","collected_at",
  "source_sha256"}], "subject": {...}, "integrity": {"canonical_hash": ...}}`.
  `collected_at` = data do commit que tocou a fonte por último (não "agora"): a mesma entrada gera
  a mesma saída.

## Cenário (sequência) — uma execução no CI

```mermaid
sequenceDiagram
  participant CI as Esteira do project
  participant PSE as pse-suite (commit fixado)
  participant EXP as export_project_evidence
  participant CC as common-controls
  CI->>PSE: pse --path . → laudo
  PSE-->>CI: laudo-pse-1.0
  CI->>PSE: pse evidence-bundle (suite_commit do contexto)
  PSE-->>CI: evidence-bundle (hash ADR-002)
  CI->>EXP: exportar (mapa + fontes + schemas)
  EXP-->>CI: project-evidence.json (subject = mesmo commit)
  CI->>CC: oscal_assessment_results --bundle --project-evidence
  CC-->>CI: OSCAL AR (controles: satisfied … blocked)
  Note over CI,CC: Hoje o molde deve sair com quase tudo not_assessed — é o resultado correto
```

## Atributos de qualidade

| Atributo | Como a decisão atende | Medida (fiscal) |
|---|---|---|
| Rastreabilidade / integridade | `sha256` de cada fonte, `subject` e hash canônico | mudar um byte da fonte muda a saída |
| Honestidade (fail-closed) | nenhuma ausência, vencimento ou condição não comprovada vira `passed` | mordidas: parecer vencido, artefato ausente, `*_approved_*` sem aprovação |
| Testabilidade / determinismo | saída ordenada; `collected_at` vem do git, não do relógio | duas execuções no mesmo commit ⇒ bytes iguais |
| Segurança e privacidade por desenho | saída só com metadados; guarda LGPD na saída | fixture com dado pessoal na fonte ⇒ saída sem o valor |
| Manutenibilidade / extensibilidade | mapa declarativo; validador por nome | novo artefato = editar o mapa (sem tocar o fiscal) |
| Portabilidade | Python + `jsonschema` + `PyYAML`, sem rede | roda offline no CI e local |
| Performance / disponibilidade | irrelevantes aqui (segundos, execução em lote) | — |

## Trade-offs (o preço de cada decisão)

| Decisão | Preço | Alternativa recusada, e por quê |
|---|---|---|
| Mapa declarativo em vez de código | mais um arquivo de configuração para manter em sincronia com o contrato | `if/else` no exportador: cada artefato novo seria edição de fiscal (contra o ADR-030) |
| Validador implementado no projeto | duas pontas precisam concordar sobre o que o nome promete | validar no common-controls: ele teria de conhecer os schemas de cada projeto |
| "Vencido" como `not_assessed` | o painel mostra menos verde | criar `expired` no enum exige mudar o contrato de lá primeiro |
| Envelope com `subject`/`integrity` antes do schema existir | campos que o consumidor ainda ignora | esperar o schema: a lacuna de amarração ficaria aberta sem pressão |
| PSE como régua principal | dependência maior de um produtor ainda sem release (estado `merged_unreleased`) | qa-suite como principal: sem commits desde 07/08/2026 e ainda sem o entrypoint `webqa` (fato registrado na CP-052) |
| Exportar só o que o molde comprova | quase tudo `not_assessed` agora | inventar aprovação ou equivalência para "ficar verde" — é o que a regra 4 do repositório proíbe |

## Consequências

- O `project` passa a fornecer a metade organizacional que hoje falta ao `common-controls`, sem
  afirmar nada além do que o molde comprova.
- Três pedidos vão ao `common-controls` (seção 6); até lá, a amarração ao commit é responsabilidade
  da esteira que chama os dois.
- A Fase 3 (uma fonte só para o inventário de dados, `generated_from`) fica mais barata: o mapa já
  nomeia a correspondência entre `governance/data-inventory.yaml` e `privacy/ropa.yaml`.

## Fiscal

- **ADR-033-A1** (`path_present`): ADR, mapa, schema do mapa, exportador e mordidas existem.
- **ADR-033-A2** (`file_matches`, com mutação): a regra fail-closed — sem validador implementado *com o nome do
  contrato*, o artefato sai `not_assessed`.
- **ADR-033-A3** (`file_matches`, com mutação): o mapa declara `project-evidence/v0.1`.
- **ADR-033-A4** (`file_lacks`): a nota livre do mapa nunca vira `reason` na saída.
- Mordidas em `tests/governance/test_project_evidence_bites.py`: uma por linha da tabela da seção 2, mais
  determinismo, amarração ao commit, hash do ADR-009, só-metadados e `source_sha256`. As regras de vencimento,
  de nome do validador e de fora-de-escopo foram desligadas à mão e os testes acusaram.

Enquanto este ADR era `proposed`, a antiga ADR-033-A2 (`path_absent`) acusava o exportador antes da hora; ela
saiu na aceitação (CP-055), como previsto.
