# Gunfight Lab.

Neste repositório está um projeto fullstack desenvolvido com **HTML, CSS e JavaScript** no front-end e **Python + Django 5.2** no back-end, com processamento de vídeo via **FFmpeg** e armazenamento de mídia em **MinIO (S3 compatível)**.

O projeto consiste em uma plataforma web multi-usuário para **análise de gameplay FPS** (*Call of Duty: Warzone* e *Battlefield 6 Redsec*), com foco em diagnóstico de trocações de curta distância (CQB), evolução por sessão, registro de setups (console/monitor/controle) e biblioteca de **Highlights** prontos em **16:9 (YouTube)** e **9:16 vertical (Shorts, Reels e TikTok)**.

<br>

<h2>✨ Principais Funcionalidades</h2>

- **Multi-usuário com isolamento de dados:** cada jogador possui seu próprio login, dashboard, sessões, setups e biblioteca de clipes.
- **Dashboard CQB:** cálculo de Win Rate geral vs Curta Distância (0–15m), ranking de causas raiz de derrota, recomendação automática de foco semanal e evolução por sessão.
- **Biblioteca & Player de Trocações:** player web com câmera lenta (`0.25x`, `0.5x`, `1x`, `2x`), avanço/recuo *frame a frame*, storyboards de 8 frames e filtros por jogo, sessão, distância e resultado.
- **Upload de Clipes & Armazenamento em Nuvem (MinIO):** envio de `.mp4` direto para bucket MinIO (com suporte a streaming via *HTTP Range* e URLs pré-assinadas) ou armazenamento local (`media/`).
- **Central de Highlights (16:9 e 9:16):** conversão automática de clipes `16:9` para formato vertical `9:16` (`1080×1920`, estilo *blur* ou *crop*) usando **FFmpeg**.
- **Análise Automática de Clipes com IA (Pluggável):** motor de IA nativo (`gameplay/ai_coach.py`) compatível com **Gemini API (`gemini-3.5-flash-lite` via Google AI Studio)** ou **Ollama local**, que analisa o storyboard de 8 frames e classifica automaticamente resultado, distância, causa raiz, arma, highlight e dica prática de coach.
- **Gestão & Auditoria de Setups com IA:** cadastro de configurações de console, monitor, controle, FOV, sensibilidade e deadzones por jogo, com **upload de prints das telas de config** e **auditoria automática por IA**.
- **Painel Administrativo:** interface administrativa customizada com **Django Jazzmin** e trilha de auditoria com **django-easy-audit**.

<br>

<h2>Pré-requisitos</h2>

- [Docker](https://www.docker.com/) e Docker Compose
- *(Opcional)* Servidor [MinIO](https://min.io/) acessível (ex.: via rede Docker ou VPN Tailscale)
- *(Opcional, para rodar fora do Docker)* Python 3.12+ e `ffmpeg`

<br>

<h2>Clone</h2>

```bash
git clone https://github.com/lucas-ioliveira/gameplay-fps.git
cd gameplay-fps
```

<br>

<h2 id="started">🚀 Primeiros passos</h2>

<p>1. Crie o arquivo de variáveis de ambiente a partir do modelo:</p>

```bash
cp envs/.env.example envs/.env
```

<p>Edite o arquivo <code>envs/.env</code> ajustando <code>SECRET_KEY</code>, <code>ALLOWED_HOSTS</code> e, caso utilize MinIO, defina <code>USE_MINIO=True</code> com o endpoint e credenciais do bucket.</p>

<br>

<p>2. Suba o container Docker na porta <code>8007</code>:</p>

```bash
docker compose -f docker-compose.yml up -d --build
```

<p>Isso fará com que todas as dependências (incluindo o <code>ffmpeg</code>) sejam instaladas, as migrações aplicadas e o servidor iniciado com Gunicorn na porta <code>8007</code>.</p>

<br>

<p>3. Verifique se o container está em execução:</p>

```bash
docker ps -a
```

<br>

<p>4. Acesse o container para criar o seu superusuário:</p>

```bash
docker exec -it gunfight_lab_app bash
```

```bash
python manage.py createsuperuser
```

<p>Com o usuário criado, acesse a aplicação em <code>http://localhost:8007</code> e o painel administrativo em <code>http://localhost:8007/admin/</code>.</p>

<br>

<h3>Rodando localmente sem Docker (venv)</h3>

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py makemigrations gameplay
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8007
```

<br>

<h2 id="ai">🤖 Motor de IA Integrado (Gemini API ou Ollama)</h2>

<p>A análise de clipes e a auditoria de setups funcionam diretamente dentro da plataforma através de um provedor pluggável configurável no <code>envs/.env</code>:</p>

- **`AI_PROVIDER=gemini` (Recomendado):** usa a **Gemini API** (`gemini-3.5-flash-lite` via [Google AI Studio](https://aistudio.google.com/)) — respostas em ~2 segundos com alta precisão visual para HUDs e prints de configuração.
- **`AI_PROVIDER=ollama` (100% local e gratuito):** conecta no **Ollama** rodando no host/VM (`OLLAMA_BASE_URL=http://172.21.0.1:11434`, ex.: `qwen3.5:9b`, `gemma3:4b`, `qwen2.5vl:7b`).

```env
AI_PROVIDER=gemini
GEMINI_API_KEY=sua_chave_ai_studio
GEMINI_MODEL=gemini-3.5-flash-lite
OLLAMA_BASE_URL=http://172.21.0.1:11434
OLLAMA_MODEL=qwen3.5:9b
```

<br>

<h2 id="storage">☁️ Armazenamento de Vídeos (MinIO / Local)</h2>

<p>Os vídeos e storyboards não são armazenados como BLOB no banco de dados — o banco guarda apenas os metadados relacionais e os arquivos de mídia são gerenciados pelo <code>django-storages</code>:</p>

- **`USE_MINIO=True`:** os uploads são enviados diretamente para o bucket configurado no **MinIO** (compatível com `boto3 >= 1.36` e acesso via VPN Tailscale), organizados por usuário:
  - `users/<username>/clips/` — vídeos `16:9` (`.mp4`)
  - `users/<username>/highlights_9x16/` — highlights verticais `9:16` (`.mp4`)
  - `users/<username>/storyboards/` — grades de 8 frames (`.jpg`)
- **`USE_MINIO=False`:** fallback automático para a pasta local `media/` (útil para desenvolvimento offline).

<h3>Importação em lote de sessões locais</h3>

<p>Caso utilize o particionador local (<code>scripts/particionar.py</code>) com gravações de HD externo, é possível importar todas as trocações, storyboards e highlights diretamente para o banco e MinIO vinculados ao seu login:</p>

```bash
python manage.py importar_dados_locais --username seu_usuario
```

<br>

<h2 id="routes">📍 Rotas</h2>

<p>Todas as rotas da plataforma exigem usuário autenticado, exceto login e cadastro.</p>

| Rota | Descrição |
| :--- | :--- |
| `/accounts/login/` | Login na plataforma |
| `/accounts/register/` | Cadastro de novos jogadores |
| `/` | **Dashboard CQB** (Win Rate geral vs curta distância, causas raiz, foco semanal e evolução por sessão) |
| `/gameplay/clips/` | Lista de trocações com filtros por jogo, sessão, distância, resultado e mídia |
| `/gameplay/clips/<id>/` | Player com câmera lenta (`0.25x`–`2x`), frame a frame, storyboard, botão **🤖 Analisar com IA** e edição |
| `/gameplay/clips/upload/` | Upload de novos clipes `.mp4` para o MinIO/local com geração automática de storyboard e análise por IA |
| `/gameplay/highlights/` | Central de **Highlights** com download `16:9` e geração/download `9:16` vertical |
| `/gameplay/setups/` | Listagem e cadastro de setups (console, monitor, controle, FOV, sensibilidade e deadzones) |
| `/gameplay/setups/<id>/` | Detalhes do setup, **upload de prints das configs** e botão **🤖 Auditar Setup com IA** |
| `/admin/` | Painel administrativo (**Django Jazzmin** + **Easy Audit**) |

<br>

**Login**

![Login](docs/img/login.png)

<br>

**Cadastre-se**

![Cadastro](docs/img/cadastro.png)

<br>

**Dashboard CQB**

<p>Ao realizar o login, o jogador visualiza seu Win Rate geral vs Curta Distância (CQB), ranking de causas raiz de derrota, foco único semanal e evolução por sessão.</p>

![Dashboard CQB](docs/img/dashboard.png)

<br>

**Biblioteca de Trocações**

<p>Lista paginada com filtros por jogo, sessão, distância, resultado e mídia, exibindo thumbnails de storyboard e status de análise da IA.</p>

![Trocações](docs/img/trocacoes.png)

<br>

**Player de Clipe &amp; Análise com IA**

<p>Reprodução direta do MinIO com câmera lenta (<code>0.25x</code>–<code>2x</code>), avanço frame a frame, storyboard de 8 frames e botão de análise automática via IA.</p>

![Player de Clipe](docs/img/player_clipe.png)

<br>

**Highlights (Canal de Cortes — 16:9 e 9:16)**

<p>Central dedicada às melhores jogadas com player embutido e download pronto em <code>16:9</code> (YouTube) e <code>9:16</code> vertical (Shorts, Reels e TikTok).</p>

![Highlights](docs/img/highlights.png)

<br>

**Setups &amp; Auditoria com IA**

<p>Cadastro de configurações por jogo (console, monitor, controle, FOV, sensibilidade e deadzones).</p>

![Setups](docs/img/setups.png)

<br>

<p>Detalhes do setup com upload de prints das telas de configuração e auditoria automática por IA.</p>

![Auditoria de Setup](docs/img/setup_auditoria.png)

<br>

<h2 id="architecture">🧩 Modelagem e Arquitetura</h2>

```mermaid
erDiagram
    User ||--o{ SetupProfile : possui
    SetupProfile ||--o{ SetupScreenshot : anexa
    User ||--o{ Session : registra
    User ||--o{ GunfightClip : analisa
    Game ||--o{ SetupProfile : referencia
    Game ||--o{ Session : pertence
    Game ||--o{ GunfightClip : classifica
    Session ||--o{ GunfightClip : agrupa
```

<h3>Estrutura de diretórios</h3>

```text
gameplay-fps/
├── core/              # Settings (Django 5.2, MinIO, WhiteNoise, Jazzmin), URLs e WSGI
├── common/            # Model Base, helpers de upload por usuário, templates base e CSS
├── accounts/          # Login, Logout e Cadastro multi-usuário
├── dashboard/         # Métricas CQB, causas raiz e evolução por sessão
├── gameplay/          # Models, Views, Forms, Services (FFmpeg) e comando de importação
├── scripts/           # Utilitário CLI de particionamento e geração de storyboards/highlights
├── envs/              # Modelo de variáveis de ambiente (.env.example)
├── Dockerfile         # Imagem Python 3.12-slim com FFmpeg
├── docker-compose.yml # Serviço gunfight_lab_app na porta 8007 (rede backend)
└── entrypoint.sh      # Migrações, collectstatic e inicialização
```

<br>

<h2>🛠️ Tecnologias Utilizadas</h2>

- **Back-end:** Python 3.12, Django 5.2, Gunicorn, WhiteNoise
- **Storage & Mídia:** MinIO (S3), `django-storages`, `boto3`, FFmpeg, Pillow
- **Admin & Auditoria:** `django-jazzmin`, `django-easy-audit`
- **Front-end:** HTML5, CSS3 (Dark Mode), JavaScript
- **Infraestrutura:** Docker & Docker Compose
