# -*- coding: utf-8 -*-
"""As paginas da barra lateral, num lugar so.

Estavam duplicadas entre gui.py e ui/shell.main(), e as duas listas foram
divergindo - a previa mostrava abas que o executavel nao tinha. Agora as duas
chamam `build()`.

Sao quatro itens, e a intencao e que continuem quatro: plataforma nova entra
como aba dentro da Queue (ui/queue_hub.py), nao como item novo aqui.
Configuracoes fica no rodape da barra lateral, no seu botao proprio.
"""


def build(app):
    """Registra as paginas na casca e devolve a casca."""
    from .queue_hub import QueueHub
    from .tab_calendar import CalendarTab
    from .tab_dashboard import DashboardTab
    from .tab_history import HistoryTab

    # A Queue vem registrada primeiro de proposito: o calendario procura o
    # hub dela (shell.page("queue")) para abrir uma linha na aba certa. A
    # ordem na barra lateral e a do pack(), acertada logo abaixo.
    app.add_page("queue", "Queue", lambda p: QueueHub(p, app),
                 title="Publishing queue",
                 hint="Everything waiting to go out, day by day.", icon="▤")
    app.add_page("calendar", "Calendar", lambda p: CalendarTab(p, app),
                 title="Calendar",
                 hint="Everything scheduled, day by day. Drag a card to another "
                      "day to move it; double-click to open it.", icon="▦",
                 before="queue")
    app.add_page("history", "History", lambda p: HistoryTab(p, app),
                 title="History", hint="Everything already published.", icon="↺")
    app.add_page("dashboard", "Analytics", lambda p: DashboardTab(p, app),
                 title="Analytics",
                 hint="How the channel is doing, and anything that failed in "
                      "the background.", icon="◔")
    from .tab_settings import SettingsPage
    app.add_page("settings", "Settings", lambda p: SettingsPage(p, app),
                 title="Settings & APIs",
                 hint="Accounts and keys, the posting schedule, folders and "
                      "backups. Nothing changes until you press Save.", nav=False)
    app.show("calendar")
    app.show("queue")
    return app
