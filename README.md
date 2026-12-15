# ViajanteUp

Agendador de vídeos para Windows: coloque os vídeos numa pasta, escolha os horários e o ViajanteUp publica sozinho no YouTube, Instagram/Facebook e TikTok.
Video scheduler for Windows: drop videos in a folder, pick the times, and ViajanteUp posts them to YouTube, Instagram/Facebook and TikTok on its own.

> Status: Fase 2 em andamento (chaves do app, auditoria do TikTok). Ainda não há build assinado nem instalador.
> Status: Phase 2 in progress (app keys, TikTok audit). No signed build or installer yet.

## Português

**Onde ficam os dados.** Configurações, contas e a fila ficam em `%APPDATA%\ViajanteUp`. Nada sai do seu PC, a não ser os envios para as redes que você conectar. As pastas de vídeos são escolhidas na primeira execução (o padrão é `Vídeos\ViajanteUp\queue` e `...\posted`) e podem ser trocadas em Configurações › Pastas e idioma.

**Primeira execução.** São três passos: idioma, pastas e conectar o YouTube (opcional, dá para fazer depois). TikTok é conectado em Configurações › Contas e chaves. Facebook/Instagram usam o seu próprio app da Meta (avançado).

**Envios automáticos.** Depois que o YouTube é conectado, o app cria a tarefa do Windows `ViajanteUp - scheduled uploads`, que roda `ViajanteUp.exe --run` nos horários da fila. A tarefa é removida pelo próprio app.

**Rodar pelo código-fonte**
```
py -3 -m pip install -r requirements.txt
py -3 gui.py
```
Coloque `ffmpeg.exe` e `ffprobe.exe` em `bin\`. Para conectar o YouTube, é preciso um `client_secret.json` (OAuth "Desktop app" do Google Cloud) em `%APPDATA%\ViajanteUp` ou ao lado do app.

**Chaves do app.** Cada pessoa entra com a própria conta; os tokens ficam só no PC dela. As chaves que identificam o programa (não dão acesso a conta nenhuma) entram no build: `client_secret.json` (Google) e `app_keys.json` (TikTok, modelo em `app_keys.example.json`), ao lado do `.exe`. Os dois arquivos ficam fora do git.

**Gerar o executável**
```
py -3 -m PyInstaller ViajanteUp.spec --noconfirm
```
Saída: `dist\ViajanteUp\ViajanteUp.exe`, com `assets\` e `bin\` copiados ao lado.

## English

**Where data lives.** Settings, accounts and the queue are stored in `%APPDATA%\ViajanteUp`. Nothing leaves your PC except the uploads to the networks you connect. Video folders are chosen on first run (default `Videos\ViajanteUp\queue` and `...\posted`) and can be changed in Settings › Folders & Language.

**First run.** Three steps: language, folders, and connecting YouTube (optional, can be done later). TikTok is connected in Settings › Accounts & Keys. Facebook/Instagram use your own Meta app (advanced).

**Automatic uploads.** Once YouTube is connected, the app creates the Windows task `ViajanteUp - scheduled uploads`, which runs `ViajanteUp.exe --run` at the queue's times. The app removes the task itself.

**Run from source**
```
py -3 -m pip install -r requirements.txt
py -3 gui.py
```
Put `ffmpeg.exe` and `ffprobe.exe` in `bin\`. Connecting YouTube needs a `client_secret.json` (Google Cloud "Desktop app" OAuth client) in `%APPDATA%\ViajanteUp` or next to the app.

**App keys.** Everyone signs in with their own account; tokens stay on their own PC. The keys that identify the program (they grant access to no account) go into the build: `client_secret.json` (Google) and `app_keys.json` (TikTok, template in `app_keys.example.json`), next to the `.exe`. Both are kept out of git.

**Build the executable**
```
py -3 -m PyInstaller ViajanteUp.spec --noconfirm
```
Output: `dist\ViajanteUp\ViajanteUp.exe`, with `assets\` and `bin\` copied next to it.

**Testing with a throwaway profile:** set `VIAJANTEUP_DATA` to an empty folder to use it instead of `%APPDATA%\ViajanteUp`.

License: [MIT](LICENSE). Support: lm_carneiro@hotmail.com

Site, privacy policy and terms: https://lucaszhm.github.io/viajanteup/ (source: [docs/PRIVACY.md](docs/PRIVACY.md), [docs/TERMS.md](docs/TERMS.md)).
