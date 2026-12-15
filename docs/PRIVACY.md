# ViajanteUp — Privacy Policy

_Last updated: December 14, 2026_ · [Versão em português abaixo](#política-de-privacidade-pt-br)

ViajanteUp is a free, open-source Windows program that schedules and posts videos to the accounts you connect: YouTube, Facebook, Instagram and TikTok. It runs on your computer. **There is no ViajanteUp server, no account to create, no analytics and no advertising.**

## What the program stores, and where

Everything stays on your computer:

- **Settings and the video queue:** in `%APPDATA%\ViajanteUp`.
- **Login tokens for the networks you connect:** in `%APPDATA%\ViajanteUp`.
- **Your video files:** they stay in the folders you choose.

The developer never receives any of this data.

## What is sent, and to whom

The program only talks to services you turn on yourself:

| Service | What is sent | When |
|---|---|---|
| YouTube (Google) | The video file, title, description, tags, schedule, and comments you write | When a scheduled upload runs or you post by hand |
| TikTok | The video file, caption and the post settings you pick | Only when you click Post in the TikTok screen |
| Facebook / Instagram (Meta) | The video file and caption | When a scheduled Reel runs or you post by hand |
| AI provider you choose (Google Gemini, OpenAI or Anthropic) | The video's title, description and tags, to suggest better ones | Only if you add your own API key and use the AI button |
| Discord | A short status message | Only if you add your own webhook |
| Cloudflare (temporary link) | The video file, through a short-lived private link that Instagram downloads from | Only when posting a Reel to Instagram that way |

ViajanteUp does not sell, share or use your data for anything else.

## Data the program reads from your accounts

- **YouTube:** the channel name, and your videos' status and statistics, so the program can show them in its screens. The program uses YouTube API Services. See the [YouTube Terms of Service](https://www.youtube.com/t/terms) and the [Google Privacy Policy](https://policies.google.com/privacy).
- **TikTok:** your nickname, username, avatar and the posting options your account allows. These are needed to show which account will receive the post.
- **Meta:** the name of your Page and of the linked Instagram account.

## Permissions requested

- **YouTube:** `youtube.upload` and `youtube.force-ssl`.
- **TikTok:** `user.info.basic`, `video.upload` and `video.publish`.
- **Meta:** only what posting Reels requires. These are the Page and Instagram publishing permissions.

## Removing your data

- **On your computer:** delete the `%APPDATA%\ViajanteUp` folder. That removes every setting and token.
- **Revoking access on each network:**
  - [Google account permissions](https://myaccount.google.com/permissions)
  - TikTok: Settings › Security › Apps and services
  - Facebook: Settings › Apps and websites

## Children

ViajanteUp is not directed at children under 13.

## Contact

lm_carneiro@hotmail.com

---

## Política de privacidade (PT-BR)

_Última atualização: 14/12/2026_

O ViajanteUp é um programa gratuito e de código aberto para Windows. Ele agenda e publica vídeos nas contas que você conectar: YouTube, Facebook, Instagram e TikTok. Ele roda no seu computador. **Não existe servidor do ViajanteUp, cadastro, analytics nem anúncios.**

**O que fica guardado, e onde.** Tudo fica no seu computador:

- **Configurações e fila de vídeos:** em `%APPDATA%\ViajanteUp`.
- **Tokens de login das redes que você conectar:** em `%APPDATA%\ViajanteUp`.
- **Seus vídeos:** continuam nas pastas que você escolher.

O desenvolvedor não recebe nenhum desses dados.

**O que é enviado, e para quem.** O programa só fala com os serviços que você mesmo ativar:

- **YouTube, TikTok, Facebook e Instagram:** o arquivo de vídeo, o título ou legenda e as opções de postagem.
- **O provedor de IA que você escolher:** título, descrição e tags. Só se você colocar a sua própria chave.
- **Discord:** mensagens de status. Só se você colocar o seu próprio webhook.
- **Cloudflare:** um link temporário para o Instagram baixar o vídeo.

Nada é vendido nem usado para outro fim. O uso do YouTube segue os [Termos do YouTube](https://www.youtube.com/t/terms) e a [Política de Privacidade do Google](https://policies.google.com/privacy).

**Como apagar seus dados.**

- **No seu computador:** apague a pasta `%APPDATA%\ViajanteUp`. Isso remove todas as configurações e tokens.
- **Em cada rede, para revogar o acesso:**
  - Google: [permissões da conta](https://myaccount.google.com/permissions)
  - TikTok: Configurações › Segurança › Apps e serviços
  - Facebook: Configurações › Apps e sites

**Contato:** lm_carneiro@hotmail.com
