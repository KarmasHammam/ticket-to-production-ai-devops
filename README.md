<div align="center">

# 🎫 → 🚀 Ticket to Production

### Du ticket à la production, sans intervention humaine

**Un agent IA lit une demande écrite en langage naturel dans Azure Boards,<br>puis Azure Pipelines, Terraform et Ansible déploient l'application sur Azure : en ≈ 8 minutes.**

<br>

![Azure](https://img.shields.io/badge/Microsoft_Azure-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)
![Azure DevOps](https://img.shields.io/badge/Azure_DevOps-0078D7?style=for-the-badge&logo=azuredevops&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=for-the-badge&logo=terraform&logoColor=white)
![Ansible](https://img.shields.io/badge/Ansible-EE0000?style=for-the-badge&logo=ansible&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)

![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=flat-square&logo=pydantic&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Nginx](https://img.shields.io/badge/Nginx-009639?style=flat-square&logo=nginx&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?style=flat-square&logo=prometheus&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?style=flat-square&logo=grafana&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-D7FF64?style=flat-square&logo=ruff&logoColor=black)

![Tests](https://img.shields.io/badge/tests_automatiques-98-brightgreen?style=flat-square)
![Délai](https://img.shields.io/badge/ticket_→_lien-≈_8_min-blue?style=flat-square)
![Principe](https://img.shields.io/badge/L'IA_propose-le_code_décide-7c3aed?style=flat-square)

<br>

<img src="docs/assets/architecture.gif" alt="Architecture animée : du ticket à la production" width="100%">

</div>

---

## 📑 Sommaire

- [Présentation](#-présentation)
- [Contexte, problématique et objectifs](#-contexte-problématique-et-objectifs)
- [Fonctionnalités](#-fonctionnalités)
- [Architecture](#-architecture)
- [Les trois pipelines](#-les-trois-pipelines)
- [Sécurité](#-sécurité-by-design)
- [Technologies](#-technologies)
- [Structure du projet](#-structure-du-projet)
- [Installation et exécution](#-installation-et-exécution)
- [Qualité et tests](#-qualité-et-tests)
- [Démonstration](#-démonstration)
- [Limites connues et perspectives](#-limites-connues-et-perspectives)
- [Auteurs](#-auteurs)

---

## ✨ Présentation

Une personne du métier écrit simplement :

> *« Le service logistique a besoin de l'application de gestion des stocks. »*

…dans un ticket **Azure Boards**. Sans formulaire, sans ticket à l'équipe infra, sans clic dans le portail Azure, la plateforme :

1. **comprend** la demande grâce à un agent IA ;
2. **valide** chaque information avec du code déterministe ;
3. **déploie** l'application *Inventaire* (FastAPI + PostgreSQL + front statique) sur une VM Azure ;
4. **prouve** que tout fonctionne avec un test réel depuis Internet ;
5. **répond** dans le ticket avec le lien de l'application et le **coût mensuel estimé**.

> [!IMPORTANT]
> **L'IA propose, le code décide.** Le modèle de langage ne fait qu'interpréter le texte. Il n'a aucun accès à Azure, aux secrets ou au pipeline. Toute décision d'exécution passe par des règles Python testées.

---

## 🎯 Contexte, problématique et objectifs

### Contexte

Projet réalisé en binôme lors d'un **hackathon DevOps (2026)**. Les organisateurs fournissaient l'application *Inventaire* (CRUD), un environnement Azure contraint et des règles strictes : **aucune création manuelle de ressource**, aucun secret dans le dépôt, des permissions limitées.

### Problématique

Dans beaucoup d'organisations, obtenir un environnement applicatif prend des jours : formulaire, ticket, attente, configuration manuelle, erreurs. Brancher une IA « qui fait tout » est tentant, mais dangereux. **Comment automatiser de bout en bout à partir d'un texte libre, sans donner les clés de la production à un modèle de langage ?**

### Objectifs

| Objectif | Réponse apportée |
|---|---|
| ⚡ **Rapidité** | ≈ 8 minutes entre le ticket et le lien de l'application |
| 🤖 **Zéro intervention** | Aucun clic humain entre la demande et la livraison |
| 🛡️ **Sûreté** | Ticket = entrée non fiable · IA sans pouvoir · validation déterministe |
| 🔁 **Reproductibilité** | Tout en code : Terraform, Ansible, YAML de pipeline |
| ✅ **Preuve** | Vérification réelle avant d'annoncer un succès |
| 💶 **Maîtrise des coûts** | Coût mensuel estimé publié dans le ticket, limite de 2 VM |

---

## 🧩 Fonctionnalités

<table>
<tr>
<td width="50%" valign="top">

### 🧠 Compréhension du ticket
- Extraction par **LLM** (DeepSeek via Azure AI Foundry), orchestrée par **LangGraph**
- Chaque valeur extraite doit figurer **mot pour mot** dans le ticket
- Validation stricte **Pydantic** (`extra="forbid"`)
- Analyseur de secours basé sur des libellés explicites
- Trois issues : **livrer** · **demander** l'information manquante · **refuser** en expliquant

</td>
<td width="50%" valign="top">

### 🚚 Livraison automatisée
- Déclenchement d'**Azure Pipelines** par API
- **Terraform** : réseau, IP publique, NSG, VM, un état par instance
- **Ansible** : Nginx, API, PostgreSQL, configuration reproductible
- Vérification réelle de l'application avant toute annonce
- Retour du résultat dans le ticket, **même en cas d'échec**

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🛡️ Garde-fous
- Demande **autorisée et unique** (anti-doublons en SQLite)
- Région autorisée, maximum **2 VM**
- **Mode jury** : bloque toute suppression
- Suppression ciblée seulement après saisie du nom complet de l'instance

</td>
<td width="50%" valign="top">

### 📊 Observabilité
- Exporteur Prometheus maison : tickets, durées, coût estimé
- **Blackbox** : sondes HTTP toutes les 5 s
- Tableau de bord **Grafana** : état, durée, coût mensuel estimé
- Tout écoute uniquement en local (`127.0.0.1`)

</td>
</tr>
</table>

---

## 🏗️ Architecture

<div align="center">
<img src="docs/assets/architecture.png" alt="Architecture complète" width="100%">
</div>

### Flux de bout en bout

```mermaid
flowchart LR
    U([👤 Demandeur]) -->|écrit un ticket| B[Azure Boards]
    B -->|lu par| A

    subgraph A [🧠 Agent IA · service systemd]
        direction TB
        L[LLM DeepSeek<br/>propose une extraction] --> P[Pydantic strict<br/>preuve dans le ticket]
        P --> R{Règles Python}
    end

    R -->|info manquante| Q[❓ Question dans le ticket]
    R -->|invalide| X[⛔ Refus expliqué]
    R -->|valide| D

    subgraph D [🚚 Azure Pipelines · Deploy]
        direction LR
        G[Gate] --> I[Infra<br/>Terraform] --> C[Configure<br/>Ansible] --> V[Verify] --> M[Mark] --> RS[Result]
    end

    I -.crée.-> AZ
    C -.configure.-> AZ
    subgraph AZ [☁️ Microsoft Azure]
        VM[VM Ubuntu · Nginx · API · PostgreSQL]
        KV[(Key Vault)]
        ST[(État Terraform)]
    end

    RS -->|lien + coût estimé| B
    AZ -.sondé toutes les 5 s.-> O[📊 Prometheus · Grafana]
```

### Séparation des responsabilités

| Couche | Rôle | Ce qu'elle **ne peut pas** faire |
|---|---|---|
| **LLM** | Interpréter le texte libre | Accéder à Azure, aux secrets, lancer un pipeline |
| **Pydantic + règles** | Accepter, questionner ou refuser | Créer des ressources |
| **Agent (dispatch)** | Lancer Deploy pour une demande valide et unique | Modifier l'infrastructure directement |
| **Pipeline Deploy** | Créer, configurer, vérifier | Être lancé sans paramètres validés |

---

## 🔄 Les trois pipelines

| | Pipeline | Rôle | Déclenché par | Étapes |
|:-:|---|---|---|---|
| 🧪 | **CI** — [`ci.yml`](pipelines/ci.yml) | Le code est-il sain ? | À la demande | Tests Inventaire · tests agent (API simulées) · tests plateforme · Ruff |
| 🚀 | **Deploy** — [`deploy.yml`](pipelines/deploy.yml) | Livrer l'application | **L'agent IA** | `gate → infra → configure → verify → mark → result` |
| 🔧 | **Ops** — [`ops.yml`](pipelines/ops.yml) | Garder la plateforme saine | Une personne | `preflight` · `sync-secrets` · `trial` · `resilience` · `destroy` · `destroy-delivered` |

<details>
<summary><b>🔍 Détail du pipeline Deploy</b></summary>

<br>

| Étape | Ce qu'elle fait |
|---|---|
| **Gate** | Vérifie que la demande est autorisée, unique, dans la région permise et sous la limite de VM |
| **Infra** | `terraform plan/apply` : réseau, IP publique statique, NSG (port 80 seul public), VM `Standard_D2als_v6` |
| **Configure** | `ansible-playbook` : rôles `base`, `postgresql`, `inventaire`, `nginx` |
| **Verify** | [`verify_app.py`](scripts/verify_app.py) : `/health` (12 essais × 5 s), base OK, version, page d'accueil, `config.js`, **CRUD complet** (create/read/update/delete), puis vérifie que les ports **8000 et 5432 sont fermés** depuis Internet |
| **Mark** | Marque l'instance comme validée dans Azure (tags) |
| **Result** | Exécuté avec `always()` : publie le résultat et le coût estimé, succès **ou** échec |

</details>

<details>
<summary><b>🩺 Ce que vérifie <code>preflight</code> (lecture seule)</b></summary>

<br>

- l'agent et les variables de pipeline ;
- l'accès Azure et la *Foundation* (stockage de l'état Terraform, Key Vault) ;
- le Key Vault et la clé SSH ;
- la capacité disponible (quotas, limite de VM) ;
- les ressources restantes et l'horloge.

</details>

---

## 🔐 Sécurité by design

| Menace | Contre-mesure |
|---|---|
| 💉 Injection de prompt dans le ticket | Ticket traité comme **donnée non fiable** · chaque valeur doit exister mot pour mot dans le ticket · règles déterministes après le LLM |
| 🔑 Fuite de secret | Secrets dans **Azure Key Vault** · aucun secret dans le dépôt · `.gitignore` sur `*.tfstate`, `*.tfvars`, `*.env`, clés · état Terraform en **Entra ID** (aucune clé de stockage) |
| 🌐 Surface d'attaque | **Seul le port 80** est public · SSH limité à une adresse · API (8000) et PostgreSQL (5432) fermés, **vérifiés** à chaque déploiement |
| 🧨 Suppression accidentelle | **Mode jury** · confirmation par saisie du nom complet `inv-tNNN` |
| 👤 Privilèges de l'agent | Utilisateur Linux dédié `hs-ai`, sans accès à Azure ni à la clé SSH · `NoNewPrivileges` |
| 💸 Dérive des coûts | Limite de 2 VM · coût mensuel estimé publié et suivi dans Grafana |

---

## 🧰 Technologies

| Domaine | Outils |
|---|---|
| **IA & agent** | <img src="https://cdn.simpleicons.org/python" width="16"> Python · <img src="https://cdn.simpleicons.org/langchain" width="16"> LangGraph · <img src="https://cdn.simpleicons.org/pydantic" width="16"> Pydantic · DeepSeek (Azure AI Foundry) · SQLite · httpx |
| **CI/CD** | <img src="https://cdn.simpleicons.org/azuredevops" width="16"> Azure Boards · Azure Pipelines (agent auto-hébergé) |
| **Infrastructure as Code** | <img src="https://cdn.simpleicons.org/terraform" width="16"> Terraform `~> 1.17` (azurerm) · <img src="https://cdn.simpleicons.org/ansible" width="16"> Ansible |
| **Cloud** | Microsoft Azure : VM, IP publique, NSG, Key Vault, Storage (état Terraform) |
| **Application** | <img src="https://cdn.simpleicons.org/fastapi" width="16"> FastAPI · <img src="https://cdn.simpleicons.org/postgresql" width="16"> PostgreSQL · <img src="https://cdn.simpleicons.org/nginx" width="16"> Nginx · HTML/JS |
| **Observabilité** | <img src="https://cdn.simpleicons.org/prometheus" width="16"> Prometheus · Blackbox Exporter · <img src="https://cdn.simpleicons.org/grafana" width="16"> Grafana |
| **Qualité** | <img src="https://cdn.simpleicons.org/pytest" width="16"> pytest · unittest · <img src="https://cdn.simpleicons.org/ruff" width="16"> Ruff · `terraform test` |

---

## 📁 Structure du projet

```text
ticket-to-production-ai-devops/
├── agent/                    🧠 Agent IA
│   ├── src/hackshield_agent/
│   │   ├── boards.py         lecture des tickets Azure Boards, boucle de surveillance
│   │   ├── workflow.py       graphe LangGraph : extraire → valider → décider
│   │   ├── deepseek.py       appel du LLM (Azure AI Foundry)
│   │   ├── dispatch.py       lancement du pipeline Deploy et retour au ticket
│   │   ├── storage.py        mémoire SQLite : tickets, file d'attente, doublons
│   │   └── resilience.py     gestion des erreurs temporaires et des reprises
│   ├── tests/                69 tests pytest (API externes simulées)
│   └── deploy/               service systemd + script d'installation
├── pipelines/                🔄 Azure Pipelines
│   ├── ci.yml · deploy.yml · ops.yml
│   └── templates/            étapes Deploy, destruction, résilience
├── infra/                    🏗️ Terraform
│   ├── foundation/           Key Vault + stockage de l'état
│   ├── instance/             une instance applicative (un état par instance)
│   └── modules/inventaire_vm/  module VM + réseau + NSG, avec tests
├── ansible/                  ⚙️ Configuration : base, postgresql, inventaire, nginx, verify
├── scripts/                  🐍 Logique de plateforme
│   ├── gate.py               contrôle d'entrée
│   ├── infra.py              orchestration Terraform
│   ├── verify_app.py         vérification réelle de l'application
│   ├── cost.py               coût mensuel estimé (prix publics Azure)
│   ├── preflight.py · result.py · mode.py · chaos.py
│   └── sync_secrets.sh · azure_session.sh
├── monitoring/               📊 Exporteur Prometheus, configuration, tableau de bord Grafana
├── tests/platform/           29 tests unittest des scripts de plateforme
├── config/platform.yml       région autorisée, mode, limites
├── backend/ · frontend/      📦 Application Inventaire (fournie par les organisateurs)
├── packaging/                construction de l'artefact applicatif
└── docs/                     visuels et documentation de l'application
```

---

## 🚀 Installation et exécution

> [!NOTE]
> Les noms de ressources du dépôt (`my-organization`, `my-project`, `rg-myteam`, `kv-myteam-000000`, `stmyteam000000`, `pool-myteam`) sont **des exemples**. Remplacez-les par les vôtres.

### Prérequis

| Outil | Version |
|---|---|
| Abonnement **Azure** | avec un groupe de ressources dédié |
| Organisation **Azure DevOps** | projet avec Boards + Pipelines |
| **Agent Azure Pipelines** auto-hébergé | Linux (testé sous WSL / Ubuntu) |
| **Python** | 3.13 (version testée) |
| **Terraform** | `~> 1.17` |
| **Ansible** | récent, avec `ansible-playbook` |
| **Azure CLI** | connecté avec une identité autorisée |
| Endpoint **Azure AI Foundry** | modèle DeepSeek déployé |

### 1. Cloner et lancer les tests en local

```bash
git clone https://github.com/KarmasHammam/ticket-to-production-ai-devops.git
cd ticket-to-production-ai-devops

# Agent IA (API externes simulées, aucun appel réel)
cd agent && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q && ruff check .
cd ..

# Scripts de plateforme
python -m unittest discover -s tests/platform
```

### 2. Créer la Foundation (une seule fois)

```bash
cd infra/foundation
terraform init
terraform apply      # Key Vault + stockage de l'état Terraform
```

### 3. Configurer les secrets

Les secrets ne sont **jamais** écrits dans le dépôt. Ils sont stockés dans Key Vault et dans les variables secrètes d'Azure DevOps :

| Variable | Usage |
|---|---|
| `AZURE_DEVOPS_PAT` | lecture/écriture des tickets, lancement du pipeline |
| `AZURE_FOUNDRY_API_KEY` | appel du modèle DeepSeek |

Ensuite, synchronisez-les vers l'agent avec le pipeline **Ops**, action `sync-secrets`.

### 4. Installer l'agent IA en service

```bash
sudo bash agent/deploy/install.sh
systemctl status hackshield-agent
```

### 5. (Optionnel) Installer la supervision

```bash
sudo bash monitoring/install.sh   # Prometheus, Blackbox, Grafana (en local uniquement)
```

### 6. Vérifier puis créer un ticket

1. Lancez le pipeline **Ops** avec l'action `preflight` : tout doit être vert.
2. Créez une **Task** dans Azure Boards, par exemple :

```text
Le service logistique de l'équipe MyTeam a besoin de l'application
Inventaire, dans la région Italy North.
```

3. Environ 8 minutes plus tard, le ticket contient `FRONT_URL`, `API_URL` et le coût mensuel estimé.

---

## ✅ Qualité et tests

| Suite | Outil | Tests | Ce qui est couvert |
|---|---|:-:|---|
| Agent IA | pytest | **69** | extraction, validation, décisions, dispatch, résilience, stockage, avec API simulées |
| Plateforme | unittest | **29** | gate, infra, preflight, result et scripts annexes |
| Style | Ruff | ✔ | code de l'agent |
| Module Terraform | `terraform test` | fichier fourni | variables et règles du module VM ([`module.tftest.hcl`](infra/modules/inventaire_vm/tests/module.tftest.hcl)) |

```text
$ pytest -q                                   # agent
69 passed
$ python -m unittest discover -s tests/platform
Ran 29 tests ... OK
$ ruff check .
All checks passed!
```

---

## 🎬 Démonstration

| Indicateur | Valeur mesurée |
|---|---|
| ⏱️ Délai ticket → lien | **≈ 8 minutes** |
| 📦 Déploiements complets réalisés | **6**, dont **4 de bout en bout à partir d'un ticket** |
| 💶 Coût mensuel **estimé** d'une instance | ≈ 68 € (VM + disque + IP publique, prix publics Azure) |

> Le coût est une **estimation** calculée par [`cost.py`](scripts/cost.py) à partir des prix publics Azure. Ce n'est pas la facture réelle.

<div align="center">
<img src="docs/assets/architecture.png" alt="Architecture" width="85%">
</div>

---

## 🧭 Limites connues et perspectives

**Limites assumées**

- 🔍 Le texte du ticket est envoyé au LLM **sans masquage préalable des données personnelles**.
- 🧪 Le **Plan Guard** (analyse automatique du plan Terraform) et la connexion **PostgreSQL par socket Unix** restent à tester dans un environnement autorisé.
- 🖥️ L'agent tourne sur un poste de l'équipe : c'est un point unique de défaillance.

**Perspectives**

- [ ] Masquage des données personnelles avant l'envoi au LLM
- [ ] Plan Guard : refus automatique des plans Terraform hors politique
- [ ] Hébergement de l'agent sur Azure (Container Apps) avec identité managée
- [ ] Coût réel via Azure Cost Management en plus de l'estimation
- [ ] Support de plusieurs applications et de plusieurs tailles de VM
- [ ] Alerting Grafana (échec de déploiement, dérive de coût)
- [ ] Déclenchement automatique de la CI sur chaque Pull Request

---

## 👥 Auteurs

<table>
<tr>
<td align="center"><b>Hammam Karmas</b><br><a href="https://github.com/KarmasHammam">@KarmasHammam</a></td>
<td align="center"><b>El Mehdi El Khaldi</b></td>
</tr>
</table>

<div align="center">

<br>

**L'IA propose, le code décide.**

<sub>L'application Inventaire (`backend/`, `frontend/`) a été fournie par les organisateurs du hackathon. Voir <a href="docs/APPLICATION_INVENTAIRE.md">sa documentation d'origine</a>.</sub>

</div>
