---
prd_number: "002"
status: rascunho
priority: alta
created: 2026-12-01
issue: "PST-20"
depends_on: ["001"]
references:
  - "https://mygotryx.atlassian.net/browse/PST-20"
  - "docs/prds/001-linter-core-placeholders.md"
  - "docs/trd.md"
  - "docs/adrs/001-clean-core-odoo-metadata.md"
---

# PRD 002: Auditoria Bidirecional Determinística entre Módulos Odoo e Arquivos `.po`

## 1. Contexto

- **Produto/área**: Qualidade e cobertura de internacionalização (i18n) no ecossistema Odoo (`PoSentinel`).
- **Estado atual**: O comando `posentinel scan` analisa apenas as entradas já registradas dentro de um arquivo `.po`. Se um desenvolvedor ou agente automatizado adiciona novas strings traduzíveis no código de um módulo Odoo (`.py`, `.xml`, `.js`), mas ainda não exportou o arquivo `.po`, o `scan` não detecta que esses termos estão ausentes. Da mesma forma, termos removidos ou alterados no código permanecem no `.po` como entradas obsoletas sem sinalização.
- **Problema**: Para verificar se todos os termos de um módulo estão no `.po` (e vice-versa), o usuário precisa subir uma instância Odoo completa com banco de dados ativo e executar exportação via `odoo-bin`. Esse processo é lento, acoplado a ambiente e inviável em pipelines de CI/CD ou fluxos rápidos de desenvolvimento e automação.

> **Contexto técnico**: Stack, arquitetura Clean Core e convenções do projeto estão documentados no [TRD](file:///mnt/home/alexandre/Projetos/PoSentinel/docs/trd.md) e no [ADR 001](file:///mnt/home/alexandre/Projetos/PoSentinel/docs/adrs/001-clean-core-odoo-metadata.md).

---

## 2. Solução Proposta

### Visão de produto

- Disponibilizar uma varredura estática, determinística e offline (`posentinel audit`) que compara os termos traduzíveis presentes no código-fonte de módulos Odoo contra o arquivo `.po` correspondente.
- Garantir visibilidade bidirecional: identificar tanto termos do código que faltam ou não têm tradução no `.po` quanto termos do `.po` que não existem mais no código (órfãos).
- Calcular objetivamente a cobertura de tradução (%) por módulo, permitindo bloqueio seletivo em CI/CD por tipo de pendência (`missing`, `untranslated`, `orphaned`, `any` ou `none`).
- Entregar saída legível no terminal para humanos e payload JSON estruturado para automações e pipelines.

### Decisões de produto

1. **Execução 100% offline sem instância Odoo**: A auditoria deve funcionar diretamente sobre o repositório de código-fonte, sem exigir banco de dados ou `odoo-bin` em execução.
2. **Operação somente leitura**: O comando `audit` diagnostica e reporta divergências sem modificar arquivos `.po` em disco (a gravação permanece responsabilidade exclusiva de comandos dedicados como `posentinel set`).
3. **Exclusão padrão de diretórios auxiliares**: Diretórios de testes automatizados (`tests/`), migrações (`migrations/`) e artefatos de build/dependências (`node_modules/`, `*.min.js`, `.git/`) são ignorados por padrão para evitar falsos positivos de termos não expostos ao usuário final, com opção explícita para incluir testes quando necessário *(premissa — confirme ou corrija)*.

### Fora do escopo

- Geração ou escrita automática de arquivos `.pot`/`.po` a partir da varredura *(premissa — confirme ou corrija)*.
- Extração de termos dinâmicos construídos em tempo de execução (ex.: interpolações dinâmicas em variáveis ou expressões computadas) *(premissa — confirme ou corrija)*.
- Tradução automática via IA dentro do comando `audit` (o comando foca exclusivamente em auditoria determinística de cobertura).
- Suporte a formatos de tradução fora de `.po` (XLIFF, JSON, YAML).

---

## 3. Funcionalidades

### US01: Descoberta de módulos e extração determinística de termos Odoo

Como usuário do PoSentinel (desenvolvedor humano ou agente automatizado), quero apontar um módulo Odoo ou diretório de addons para extrair todos os termos traduzíveis de forma determinística, para saber exatamente quais strings do projeto exigem tradução sem subir um servidor Odoo.

**Rules:**
- Um diretório é reconhecido como módulo Odoo quando contém manifesto (`__manifest__.py` ou `__openerp__.py`).
- A varredura deve aceitar tanto o caminho de um módulo único quanto um diretório pai contendo múltiplos módulos.
- Devem ser extraídos termos traduzíveis de código Python (chamadas de tradução e definições de rótulos/ajuda de campos e seleções), arquivos XML (atributos de interface, menus, ações e textos visíveis em templates QWeb/OWL) e arquivos JavaScript (chamadas de tradução de frontend).
- Blocos marcados explicitamente para não tradução em templates (`t-translation="off"`), comentários, docstrings, scripts/estilos embutidos e strings vazias ou puramente numéricas devem ser ignorados *(premissa — confirme ou corrija)*.
- Execuções sucessivas sobre os mesmos arquivos devem produzir exatamente o mesmo conjunto e ordenação de termos.

**Edge cases:**
- Diretório informado não existe ou não contém nenhum módulo Odoo válido → encerrar com mensagem clara e código de erro operacional (`2`).
- Arquivo-fonte isolado com erro de sintaxe ou encoding legado (`latin-1`) → tentar fallback de leitura; caso o arquivo permaneça inválido, registrar aviso no resumo do módulo sem interromper a auditoria dos demais arquivos *(premissa — confirme ou corrija)*.
- Diretório `tests/` contendo strings de asserção → ignorado por padrão; incluído apenas quando o usuário solicitar explicitamente.

### US02: Reconciliação bidirecional entre código-fonte e arquivo `.po`

Como usuário do PoSentinel, quero comparar os termos extraídos do módulo contra o arquivo `.po` nos dois sentidos, para identificar termos sem entrada, termos sem tradução, termos pendentes de revisão e entradas órfãs.

**Rules:**
- Cada termo único deve ser classificado em exatamente um dos 5 estados determinísticos:
  1. `translated`: presente no código e no `.po`, com tradução preenchida e sem marcação `fuzzy`.
  2. `untranslated`: presente no código e no `.po`, com tradução vazia.
  3. `fuzzy`: presente no código e no `.po`, marcado com flag `#, fuzzy`.
  4. `missing_in_po`: presente no código e ausente no `.po`.
  5. `orphaned_in_po`: presente no `.po` e ausente no código-fonte.
- A reconciliação deve normalizar quebras de linha (`CRLF` vs `LF`) para evitar falsos positivos entre sistemas operacionais.
- A cobertura percentual do módulo (`coverage_percent`) deve refletir a razão `translated / total_code_terms`, sendo `100%` quando o módulo não possui termos traduzíveis *(premissa — confirme ou corrija)*.
- O usuário deve poder suprimir a listagem/contagem de termos órfãos quando mantiver entradas legadas intencionalmente.

**Edge cases:**
- Módulo sem arquivo `i18n/<idioma>.po` correspondente → não abortar; reportar todos os termos extraídos como `missing_in_po` com cobertura `0%` *(premissa — confirme ou corrija)*.
- Caminho explícito de `.po` informado pelo usuário não existe → interromper com erro operacional (`2`).
- Caminho explícito de `.po` informado ao auditar múltiplos módulos simultaneamente → recusar com erro operacional (`2`), pois um `.po` específico não representa múltiplos módulos.

### US03: Relatórios legíveis, saída JSON e controle de pipeline (CI/CD)

Como usuário humano, pipeline de CI/CD ou agente de IA, quero consumir o resultado da auditoria em tabela no terminal ou JSON estruturado com códigos de saída semânticos, para automatizar bloqueios de entrega e alimentar fluxos de correção.

**Rules:**
- O idioma alvo padrão deve ser obtido da configuração do projeto (`posentinel.toml`, padrão `pt_BR`), podendo ser sobrescrito via linha de comando.
- O formato `console` deve exibir cabeçalho por módulo (caminho do `.po`, totais e % de cobertura), tabela com as divergências (status, termo, arquivo/linha de origem e linha no `.po`) e resumo consolidado.
- O formato `json` deve emitir estrutura estável contendo metadados do módulo, contadores por status, `coverage_percent`, avisos e lista detalhada de itens com suas ocorrências no código.
- Os códigos de saída devem obedecer ao critério de falha configurado (`missing`, `untranslated`, `orphaned`, `any` ou `none`): `0` quando aprovado, `1` quando houver divergências no nível selecionado e `2` em erros operacionais.

**Edge cases:**
- Módulo 100% traduzido e sem órfãos → não imprimir tabela de divergências vazia no console; exibir apenas o cabeçalho e o resumo confirmando `100%` e sair com código `0` *(premissa — confirme ou corrija)*.
- Divergências apenas de termos órfãos com critério de falha `missing` ou `untranslated` → listar os órfãos no relatório, mas encerrar com código `0`.

### US04: Documentação e ajuda interativa (`--help`) atualizadas

Como usuário humano ou agente automatizado, quero consultar o `--help` do aplicativo e a documentação oficial (`README.md` e guias de uso) com exemplos reais, opções e códigos de saída do `posentinel audit`, para descobrir e operar a ferramenta corretamente sem precisar ler o código-fonte.

**Rules:**
- O `--help` raiz (`posentinel --help`) deve listar o comando `audit` e incluir exemplos de uso e menção ao fluxo de auditoria bidirecional no guia de uso.
- O `--help` do subcomando (`posentinel audit --help`) deve apresentar descrição clara, opções documentadas, exemplos práticos (módulo único, diretório de addons, `--format json`, `--fail-on`, `--ignore-orphans`) e legenda explícita dos códigos de saída (`0`, `1`, `2`).
- O `README.md` deve documentar a auditoria bidirecional nas funcionalidades principais, no guia rápido de uso e nos exemplos de integração com CI/CD.
- A documentação técnica de referência interna do projeto (`posentinel-spec`) deve refletir o novo contrato CLI e a nova estrutura de módulos *(premissa — confirme ou corrija)*.

**Edge cases:**
- Usuário executa `posentinel --help` em terminal estreito (80 colunas) → textos de ajuda e exemplos permanecem legíveis sem truncamento crítico de flags ou exit codes *(premissa — confirme ou corrija)*.
- Usuário busca por `audit` no `README.md` para configurar CI/CD → encontra snippet copiável com `--format json` e `--fail-on`.

---

## 4. Fluxo de Negócio

```text
Alvo informado (módulo ou raiz de addons)
   │
   ▼
Contém módulo(s) Odoo válidos?
   ├── não ──▶ Erro operacional (exit 2)
   └── sim ──▶ Extrai termos do código (.py, .xml, .js)
                  │
                  ▼
               Arquivo .po alvo existe?
                  ├── não (automático) ──▶ Todos os termos = missing_in_po (0%)
                  ├── não (--po explícito) ──▶ Erro operacional (exit 2)
                  └── sim ──▶ Reconcilia Código <-> .po
                                 │
                                 ├── Código -> .po: translated | untranslated | fuzzy | missing_in_po
                                 └── .po -> Código: orphaned_in_po (se não suprimido)
                                        │
                                        ▼
                               Divergência atinge critério --fail-on?
                                 ├── sim ──▶ Emite relatório + exit 1
                                 └── não ──▶ Emite relatório + exit 0
```

---

## 5. Critérios de Aceite

### 5a. Critérios de aceite da feature

| Critério | Razão de negócio | Como verificar (observável) |
|---|---|---|
| Descoberta automática de módulo único ou múltiplos módulos com manifesto Odoo | Evitar configuração manual módulo a módulo em repositórios com dezenas de addons | Executar `posentinel audit <dir>` em um módulo isolado e em um diretório pai com múltiplos módulos; ambos retornam resumo por módulo |
| Extração determinística em `.py`, `.xml` e `.js` sem instância Odoo | Permitir validação em CI/CD e máquinas locais sem banco de dados ativo | Executar duas vezes seguidas sobre o mesmo módulo com `--format json` e confirmar saída idêntica byte a byte |
| Detecção bidirecional dos 5 estados (`translated`, `untranslated`, `fuzzy`, `missing_in_po`, `orphaned_in_po`) | Garantir que nenhum termo novo fique sem tradução e nenhum termo obsoleto polua o `.po` | Auditar módulo de referência contendo os 5 cenários e verificar contagem e classificação exatas no JSON |
| Suporte a supressão de órfãos (`--ignore-orphans`) e inclusão opcional de testes | Permitir adoção gradual em projetos legados que preservam histórico no `.po` | Executar com `--ignore-orphans` e confirmar `orphaned_in_po == 0` nos itens e contadores |
| Controle de bloqueio granular via `--fail-on` e exit codes `0`/`1`/`2` | Permitir que times definam políticas progressivas (ex.: bloquear apenas `missing` inicialmente) | Verificar exit code `0` para `--fail-on missing` quando só há termos vazios, e `1` para `--fail-on untranslated` ou `any` |
| Respeito à configuração em `posentinel.toml` com precedência para flags CLI | Evitar repetição de `--lang` em projetos padronizados | Configurar `target_language` no arquivo TOML e validar uso automático sem flag, além de override quando `--lang` é passado |
| Ajuda interativa (`--help`) e documentação (`README.md`) completas e consistentes com o comportamento real | Reduzir atrito de adoção por humanos e descoberta por agentes via CLI | Executar `posentinel --help` e `posentinel audit --help` verificando exemplos e exit codes, e validar seção dedicada no `README.md` |

### 5b. Métricas de sucesso

| Métrica | Baseline (fonte) | Meta | Prazo | Mín. aceitável | Responsável |
|---|---|---|---|---|---|
| Precisão na detecção de termos ausentes/órfãos em módulos de referência | A levantar (comparação com exportação nativa Odoo em 3 módulos piloto) *(premissa — confirme ou corrija)* | ≥ 95% de aderência frente ao `.pot` nativo do Odoo | 30 dias após release *(premissa — confirme ou corrija)* | ≥ 90% nos padrões Python/XML/JS suportados *(premissa — confirme ou corrija)* | Maintainer PoSentinel *(premissa — confirme ou corrija)* |
| Taxa de falsos positivos de sintaxe em módulos válidos | 0% (não havia auditoria de código-fonte antes desta feature) | < 2% em repositórios Odoo padrão *(premissa — confirme ou corrija)* | 30 dias após release *(premissa — confirme ou corrija)* | < 5% *(premissa — confirme ou corrija)* | Maintainer PoSentinel *(premissa — confirme ou corrija)* |

---

## 6. Milestones

### Milestone 1: Auditoria de Código e Reconciliação Bidirecional

**Por que é um marco:** Entrega ao usuário a capacidade completa de auditar módulos Odoo offline contra seus arquivos `.po` e identificar 100% das lacunas nos dois sentidos.

**Funcionalidades:** US01, US02

**Checklist de aceite** (marcado pelo Aprovador após a implementação):
- [ ] Descoberta automática de módulo único e múltiplos módulos via manifesto Odoo funciona sem erro.
- [ ] Extração determinística captura termos em `.py`, `.xml` e `.js` respeitando exclusões padrão.
- [ ] Reconciliação classifica corretamente `translated`, `untranslated`, `fuzzy`, `missing_in_po` e `orphaned_in_po`.
- [ ] Módulo sem `.po` reporta todos os termos como `missing_in_po` com cobertura `0%`.

**Aprovador:** Product Owner / Maintainer PoSentinel *(premissa — confirme ou corrija)*

### Milestone 2: Experiência CLI, Automação JSON, Help e Documentação

**Por que é um marco:** Torna a auditoria autodescritiva e consumível tanto por desenvolvedores no terminal quanto por pipelines de CI/CD e agentes automatizados de tradução.

**Funcionalidades:** US03, US04

**Checklist de aceite** (marcado pelo Aprovador após a implementação):
- [ ] Comando `posentinel audit` disponível com saída `console` (Rich) e `json` estruturado.
- [ ] Flags `--fail-on`, `--ignore-orphans`, `--include-tests`, `--lang`, `--po` e `--config` operacionais e consistentes.
- [ ] Exit codes `0`, `1` e `2` verificados para aprovação, divergência e erro operacional.
- [ ] `posentinel --help`, `posentinel audit --help` e `README.md` revisados com exemplos, opções e exit codes atualizados.

**Aprovador:** Product Owner / Maintainer PoSentinel *(premissa — confirme ou corrija)*

---

## 7. Riscos e Dependências

| Risco | Impacto | Mitigação | Status |
|---|---|---|---|
| Padrões dinâmicos de código Odoo não capturados estaticamente (ex.: strings geradas via reflexão ou modelos em banco) | Médio | Documentar limites da análise estática e manter extratores modulares para evolução incremental | Monitorando |
| Falsos órfãos quando termos vêm de dados carregados apenas em runtime ou módulos herdados | Médio | Disponibilizar flag `--ignore-orphans` e `--fail-on` granular | Mitigado |
| Diferenças de comportamento entre versões do Odoo (ex.: `self.env._()` no Odoo 18+ vs `_()` clássico) | Médio | Suportar explicitamente ambas as convenções desde o lançamento inicial | Mitigado |

**Dependências:**

| Dependência | Tipo | Status | Impacto se bloqueado |
|---|---|---|---|
| PRD 001 — Parser e modelo de entradas `.po` | Interna | Disponível | Impede leitura normalizada de `.po` para reconciliação |

---

## 8. Referências

- [PST-20 no Jira](https://mygotryx.atlassian.net/browse/PST-20) — História de usuário e critérios de aceite originais
- [PRD 001: Linter Determinístico Core](file:///mnt/home/alexandre/Projetos/PoSentinel/docs/prds/001-linter-core-placeholders.md) — Definição base de leitura e normalização de `.po`
- [TRD do PoSentinel](file:///mnt/home/alexandre/Projetos/PoSentinel/docs/trd.md) — Padrões técnicos e convenções globais
- [ADR 001: Clean Core](file:///mnt/home/alexandre/Projetos/PoSentinel/docs/adrs/001-clean-core-odoo-metadata.md) — Isolamento de bibliotecas externas de parsing

---

## 9. Registro de Decisões

- **2026-12-01:** Definido `depends_on: ["001"]` porque a reconciliação bidirecional pressupõe a leitura normalizada de entradas `.po`, estados `fuzzy`/`untranslated` e modelo de metadados definidos no PRD 001.
- **2026-12-01:** Optado por comando dedicado (`posentinel audit`) em vez de embutir na rotina do `posentinel scan`, preservando a responsabilidade única do `scan` (linting de `.po`) e evitando quebra de compatibilidade em pipelines existentes *(premissa — confirme ou corrija)*.
- **2026-12-01:** Definido modo somente leitura no `audit` para manter previsibilidade em CI/CD; alterações no `.po` seguem via `posentinel set` *(premissa — confirme ou corrija)*.
- **2026-12-02:** Incluída a revisão de `--help` (raiz e subcomando) e documentação (`README.md` / spec interna) como escopo obrigatório do Milestone 2 (US04), garantindo autodescoberta da feature por usuários e agentes.
