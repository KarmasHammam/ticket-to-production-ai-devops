<div align="center">

# Ticket to Production

**Du ticket à la production, sans intervention humaine.**

Un agent IA lit une demande écrite en langage naturel dans Azure Boards.<br>
Azure Pipelines, Terraform et Ansible déploient ensuite l'application sur Azure, en environ 8 minutes.

<br>

![Azure](https://img.shields.io/badge/Microsoft_Azure-0078D4?style=flat-square&logo=microsoftazure&logoColor=white)
![Azure DevOps](https://img.shields.io/badge/Azure_DevOps-0078D7?style=flat-square&logo=azuredevops&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=flat-square&logo=terraform&logoColor=white)
![Ansible](https://img.shields.io/badge/Ansible-EE0000?style=flat-square&logo=ansible&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?style=flat-square&logo=prometheus&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?style=flat-square&logo=grafana&logoColor=white)
![Tests](https://img.shields.io/badge/tests-98_passing-2ea44f?style=flat-square)

</div>

---

## Sommaire

1. [Présentation](#présentation)
2. [Contexte et objectifs](#contexte-et-objectifs)
3. [Architecture](#architecture)
4. [Pipelines](#pipelines)
5. [Sécurité](#sécurité)
6. [Technologies](#technologies)
7. [Structure du projet](#structure-du-projet)
8. [Installation](#installation)
9. [Tests et résultats](#tests-et-résultats)
10. [Limites et perspectives](#limites-et-perspectives)
11. [Auteurs](#auteurs)

---

## Présentation

Une personne du métier écrit dans un ticket Azure Boards :

> *« Le service logistique a besoin de l'application de gestion des stocks. »*

La plateforme comprend la demande, valide chaque information, déploie l'application *Inventaire* (FastAPI, PostgreSQL, front statique) sur une VM Azure, vérifie qu'elle fonctionne depuis Internet, puis répond dans le ticket avec le lien et le coût mensuel estimé.

> [!IMPORTANT]
> **Principe de conception : l'IA propose, le code décide.**
> Le modèle de langage interprète uniquement le texte. Il n'a accès ni à Azure, ni aux secrets, ni au pipeline. Toute décision d'exécution passe par des règles Python testées.

---

## Contexte et objectifs

Projet réalisé en binôme lors d'un hackathon DevOps (2026). Les organisateurs fournissaient l'application *Inventaire* et un environnement Azure aux règles strictes : aucune création manuelle de ressource, aucun secret dans le dépôt, des permissions limitées.

**Problématique.** Obtenir un environnement applicatif prend souvent des jours : formulaire, ticket, attente, configuration manuelle. Une IA peut accélérer ce processus, mais lui confier la production est risqué. Comment automatiser de bout en bout à partir d'un texte libre, sans donner les clés de la production à un modèle de langage ?

| Objectif | Réponse |
|---|---|
| Rapidité | Environ 8 minutes entre le ticket et le lien |
| Automatisation complète | Aucune action humaine entre la demande et la livraison |
| Sûreté | Ticket traité comme une entrée non fiable, validation déterministe |
| Reproductibilité | Infrastructure et configuration entièrement décrites en code |
| Preuve | Vérification réelle avant d'annoncer un succès |
| Maîtrise des coûts | Coût estimé publié dans le ticket, limite de 2 VM |

---

## Architecture

<div align="center">
<img src="docs/assets/architecture.gif" alt="Architecture de la plateforme" width="100%">
</div>

<br>

Le traitement se déroule en quatre phases :

| Phase | Composant | Fonctionnement |
|---|---|---|
| **1. Demande** | Azure Boards | Le métier décrit son besoin en langage naturel, sans formulaire. |
| **2. Compréhension** | Agent IA (service systemd) | DeepSeek, orchestré par LangGraph, propose une extraction. Chaque valeur doit figurer mot pour mot dans le ticket. Pydantic (mode strict) et des règles Python décident : livrer, demander l'information manquante, ou refuser en expliquant. SQLite garde l'historique et bloque les doublons. |
| **3. Livraison** | Azure Pipelines | Le pipeline Deploy crée l'infrastructure avec Terraform, configure la VM avec Ansible, puis vérifie l'application. |
| **4. Production** | Microsoft Azure | Une VM Ubuntu héberge Nginx, l'API et PostgreSQL. Seul le port 80 est public. Key Vault stocke les secrets ; un compte de stockage conserve l'état Terraform. |

La supervision (Prometheus, Blackbox Exporter, Grafana) sonde les applications toutes les 5 secondes et suit l'état des tickets, la durée des déploiements et le coût estimé.

**Séparation des responsabilités**

| Couche | Peut | Ne peut pas |
|---|---|---|
| LLM | Interpréter le texte | Accéder à Azure, aux secrets ou au pipeline |
| Validation (Pydantic, règles) | Accepter, questionner, refuser | Créer des ressources |
| Agent | Lancer Deploy pour une demande valide et unique | Modifier l'infrastructure directement |
| Pipeline Deploy | Créer, configurer, vérifier | Démarrer sans paramètres validés |

---

## Pipelines

| Pipeline | Rôle | Déclenchement | Contenu |
|---|---|---|---|
| [`ci.yml`](pipelines/ci.yml) | Contrôler la qualité du code | Manuel | Tests de l'application, de l'agent (API simulées) et des scripts, analyse Ruff |
| [`deploy.yml`](pipelines/deploy.yml) | Livrer l'application | Agent IA, par API | `gate` → `infra` → `configure` → `verify` → `mark` → `result` |
| [`ops.yml`](pipelines/ops.yml) | Exploiter la plateforme | Manuel | `preflight`, `sync-secrets`, `trial`, `resilience`, `destroy`, `destroy-delivered` |

<details>
<summary><b>Détail des étapes de Deploy</b></summary>

<br>

| Étape | Rôle |
|---|---|
| `gate` | Vérifie que la demande est autorisée, unique, dans la région permise et sous la limite de VM |
| `infra` | Terraform : réseau, IP publique statique, NSG, VM `Standard_D2als_v6` |
| `configure` | Ansible : rôles `base`, `postgresql`, `inventaire`, `nginx` |
| `verify` | [`verify_app.py`](scripts/verify_app.py) : santé de l'API et de la base, page d'accueil, CRUD complet depuis l'IP publique, puis contrôle que les ports 8000 et 5432 sont fermés |
| `mark` | Marque l'instance comme validée (tags Azure) |
| `result` | Exécuté dans tous les cas (`always()`) : publie le résultat et le coût estimé dans le ticket |

</details>

<details>
<summary><b>Contrôles de <code>preflight</code> (lecture seule)</b></summary>

<br>

Agent et variables de pipeline, accès Azure et Foundation, Key Vault et clé SSH, capacité disponible, ressources restantes, horloge.

</details>

---

## Sécurité

| Risque | Mesure |
|---|---|
| Injection de prompt | Ticket traité comme donnée non fiable ; valeurs vérifiées mot pour mot ; règles déterministes après le LLM |
| Fuite de secret | Secrets dans Azure Key Vault ; aucun secret dans le dépôt ; état Terraform accédé via Entra ID, sans clé de stockage |
| Exposition réseau | Seul le port 80 est public ; SSH limité à une adresse ; fermeture des ports 8000 et 5432 vérifiée à chaque déploiement |
| Suppression accidentelle | Mode jury qui bloque toute suppression ; confirmation par saisie du nom complet de l'instance |
| Privilèges de l'agent | Utilisateur Linux dédié, sans accès à Azure ni à la clé SSH ; `NoNewPrivileges` |
| Dérive des coûts | Limite de 2 VM ; coût estimé publié et suivi dans Grafana |

---

## Technologies

| Domaine | Outils |
|---|---|
| Agent IA | Python, LangGraph, Pydantic, DeepSeek (Azure AI Foundry), SQLite, httpx |
| CI/CD | Azure Boards, Azure Pipelines (agent auto-hébergé) |
| Infrastructure as Code | Terraform `~> 1.17` (provider azurerm), Ansible |
| Cloud | Azure : VM, IP publique, NSG, Key Vault, Storage |
| Application | FastAPI, PostgreSQL, Nginx, HTML/JavaScript |
| Observabilité | Prometheus, Blackbox Exporter, Grafana |
| Qualité | pytest, unittest, Ruff, `terraform test` |

---

## Structure du projet

```text
.
├── agent/                     Agent IA
│   ├── src/hackshield_agent/  boards, workflow, deepseek, dispatch, storage, resilience
│   ├── tests/                 tests pytest avec API externes simulées
│   └── deploy/                service systemd et script d'installation
├── pipelines/                 ci.yml, deploy.yml, ops.yml et templates
├── infra/
│   ├── foundation/            Key Vault et stockage de l'état Terraform
│   ├── instance/              une instance applicative, un état par instance
│   └── modules/inventaire_vm/ module VM, réseau et NSG, avec tests
├── ansible/                   rôles base, postgresql, inventaire, nginx, verify
├── scripts/                   gate, infra, verify_app, cost, preflight, result, mode
├── monitoring/                exporteur Prometheus, configuration, tableau de bord Grafana
├── tests/platform/            tests unittest des scripts
├── config/platform.yml        région autorisée, mode, limites
├── backend/, frontend/        application Inventaire (fournie par les organisateurs)
├── packaging/                 construction de l'artefact applicatif
└── docs/                      visuels et documentation de l'application
```

---

## Installation

> [!NOTE]
> Les noms de ressources du dépôt (`my-organization`, `my-project`, `rg-myteam`, `kv-myteam-000000`, `stmyteam000000`, `pool-myteam`) sont des exemples à remplacer.

**Prérequis :** abonnement Azure avec un groupe de ressources dédié, projet Azure DevOps (Boards et Pipelines), agent Azure Pipelines auto-hébergé sous Linux, Python 3.13, Terraform `~> 1.17`, Ansible, Azure CLI, modèle DeepSeek déployé sur Azure AI Foundry.

**1. Lancer les tests en local**

```bash
git clone https://github.com/KarmasHammam/ticket-to-production-ai-devops.git
cd ticket-to-production-ai-devops

cd agent && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q && ruff check .
cd .. && python -m unittest discover -s tests/platform
```

**2. Créer la Foundation (une seule fois)**

```bash
cd infra/foundation && terraform init && terraform apply
```

**3. Configurer les secrets**

Les secrets sont stockés dans Key Vault et dans les variables secrètes d'Azure DevOps, jamais dans le dépôt. Ils sont ensuite synchronisés vers l'agent par le pipeline Ops (`sync-secrets`).

| Variable | Usage |
|---|---|
| `AZURE_DEVOPS_PAT` | Lecture et écriture des tickets, lancement du pipeline |
| `AZURE_FOUNDRY_API_KEY` | Appel du modèle DeepSeek |

**4. Installer l'agent et, si besoin, la supervision**

```bash
sudo bash agent/deploy/install.sh
sudo bash monitoring/install.sh      # optionnel, écoute en local uniquement
```

**5. Déployer**

Lancer le pipeline Ops avec l'action `preflight`, puis créer une Task dans Azure Boards, par exemple :

```text
Le service logistique de l'équipe MyTeam a besoin de l'application
Inventaire, dans la région Italy North.
```

Le ticket reçoit ensuite `FRONT_URL`, `API_URL` et le coût mensuel estimé.

---

## Tests et résultats

| Suite | Outil | Nombre | Couverture |
|---|---|:-:|---|
| Agent IA | pytest | 69 | extraction, validation, décisions, dispatch, résilience, stockage |
| Plateforme | unittest | 29 | gate, infra, preflight, result, scripts annexes |
| Style | Ruff | — | code de l'agent |
| Module Terraform | `terraform test` | — | [`module.tftest.hcl`](infra/modules/inventaire_vm/tests/module.tftest.hcl) |

| Indicateur | Valeur |
|---|---|
| Délai entre le ticket et le lien | environ 8 minutes |
| Déploiements complets réalisés | 6, dont 4 de bout en bout à partir d'un ticket |
| Coût mensuel estimé d'une instance | environ 68 € (VM, disque, IP publique) |

Le coût est une estimation calculée par [`cost.py`](scripts/cost.py) à partir des prix publics Azure, et non la facture réelle.

---

## Limites et perspectives

**Limites connues**

- Le texte du ticket est envoyé au LLM sans masquage préalable des données personnelles.
- Le Plan Guard (analyse du plan Terraform) et la connexion PostgreSQL par socket Unix restent à tester dans un environnement autorisé.
- L'agent tourne sur un poste de l'équipe, ce qui en fait un point unique de défaillance.

**Évolutions envisagées**

- Masquage des données personnelles avant l'appel au LLM
- Plan Guard : refus automatique des plans Terraform hors politique
- Hébergement de l'agent sur Azure avec identité managée
- Coût réel via Azure Cost Management, en complément de l'estimation
- Prise en charge de plusieurs applications et tailles de VM
- Alertes Grafana sur les échecs et les dérives de coût
- Exécution automatique de la CI sur chaque Pull Request

---

## Auteurs

**Hammam Karmas** · [@KarmasHammam](https://github.com/KarmasHammam)<br>
**El Mehdi El Khaldi**

<sub>L'application Inventaire (`backend/`, `frontend/`) a été fournie par les organisateurs du hackathon. Voir sa <a href="docs/APPLICATION_INVENTAIRE.md">documentation d'origine</a>.</sub>
