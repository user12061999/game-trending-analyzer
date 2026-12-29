"""Shared display names and plain-text quoting for prototype documents."""

SIGNAL_NAMES = {'all': 'Mọi tín hiệu', 'surge': 'Tăng mạnh', 'steady': 'Tăng liên tiếp',
                'entry': 'Vào Top 50', 'early': 'Xu hướng sớm', 'multi': 'Tăng ở nhiều thị trường'}
PLATFORM_NAMES = {'mobile_appstore': 'iOS', 'mobile_googleplay': 'Android', 'pc_steam': 'Steam'}
CHART_NAMES = {'top_free': 'Miễn phí', 'top_grossing': 'Doanh thu', 'most_played': 'Chơi nhiều'}


def markdown_text(text):
    """Keep user and chart text on one line and inert in exported Markdown."""
    return ''.join('\\' + c if c in '\\`*_{}[]<>!|~&#' else c for c in ' '.join(text.split()))


def reference_text(game):
    platform = PLATFORM_NAMES.get(game['platform'], game['platform'])
    chart = CHART_NAMES.get(game['ranking_type'], game['ranking_type'])
    movement = 'vào Top 50' if game['entry'] else f"tăng {game['gain']} bậc"
    return (f"{game['title']} · {platform} / {game['country'].upper()} / {chart} · "
            f"hạng {game['rank']}, {movement} · {game['basis']}")
