#!/usr/bin/python3
"""A compact live monitor for Linux memory and swap."""

from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Thread

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk, Pango

from app_usage import program_key, read_app_usage


APP_ID = "local.xukeyin.MemorySwapMonitor"
MEMINFO = Path("/proc/meminfo")
GIB = 1024 * 1024
HISTORY_SECONDS = 60
DETAIL_INTERVAL_SECONDS = 4
RAM_COLOR = "#3d8ff5"
SWAP_COLOR = "#db7830"
CSS = b"""
.monitor-card {
  border-radius: 14px;
  background-color: var(--card-bg-color);
  box-shadow: 0 1px 3px alpha(black, 0.13);
  padding: 13px 15px;
}
.metric-title { font-weight: 650; }
.metric-value { font-size: 22px; font-weight: 700; }
.metric-percent { font-weight: 700; }
.monitor-bar trough { min-height: 5px; }
.monitor-bar progress { min-height: 5px; }
.app-usage-list { background-color: transparent; }
.app-usage-row { padding: 4px 5px; }
.swap-bar progress { background-color: #db7830; }
.ram-bar progress { background-color: #3d8ff5; }
"""


def read_usage():
    """Return (total, available) in KiB for RAM, followed by swap."""
    keys = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
    values = {}
    for line in MEMINFO.read_text(encoding="ascii").splitlines():
        name, _, value = line.partition(":")
        if name in keys:
            values[name] = int(value.split()[0])
    return (
        (values["MemTotal"], values["MemAvailable"]),
        (values["SwapTotal"], values["SwapFree"]),
    )


def gib(kib):
    if 0 < kib < 1024:
        return f"{kib} KiB"
    if 0 < kib < GIB:
        return f"{kib / 1024:.1f} MiB"
    return f"{kib / GIB:.2f} GiB"


def label(text="", css_class=None, xalign=0):
    widget = Gtk.Label(label=text, xalign=xalign)
    if css_class:
        widget.add_css_class(css_class)
    return widget


def desktop_names():
    """Use the desktop menu name when an executable matches an installed app."""
    names = {APP_ID: "内存监视器", "python": "Python"}
    generic = {"bash", "bwrap", "electron", "env", "flatpak", "sh", "snap", "zsh"}
    for app in Gio.AppInfo.get_all():
        if not app.should_show():
            continue
        program = program_key(app.get_executable() or "")
        if program and program not in generic and program != ".":
            names.setdefault(program, app.get_display_name())
        app_id = (app.get_id() or "").removesuffix(".desktop").casefold()
        if app_id:
            names.setdefault(app_id, app.get_display_name())
    return names


class AppUsageDetails(Gtk.Expander):
    def __init__(self, empty_text):
        super().__init__(label="按应用查看占用")
        self.empty_text = empty_text
        self.rows = []

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("app-usage-list")
        self.list_box.set_show_separators(True)
        self.scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            max_content_height=151,
            propagate_natural_height=True,
        )
        self.scroll.set_child(self.list_box)
        self.scroll.set_visible(False)
        box.append(self.scroll)

        self.caption = label("正在读取应用占用…", "caption")
        self.caption.add_css_class("dim-label")
        self.caption.set_wrap(True)
        box.append(self.caption)
        self.set_child(box)

    def update(self, apps, metric, names):
        if apps is None:
            self.scroll.set_visible(False)
            self.caption.set_label("暂时无法读取应用占用，稍后重试")
            return

        entries = [
            (names.get(key, app.name), getattr(app, metric), app.estimated)
            for key, app in apps.items()
            if getattr(app, metric) > 0
        ]
        entries.sort(key=lambda entry: (-entry[1], entry[0].casefold()))
        while len(self.rows) > len(entries):
            row, _, _ = self.rows.pop()
            self.list_box.remove(row)

        for index, (name, size, estimated) in enumerate(entries):
            if index == len(self.rows):
                row = Gtk.ListBoxRow(activatable=False, selectable=False)
                row_content = Gtk.Box(spacing=12)
                row_content.add_css_class("app-usage-row")
                application = label()
                application.set_hexpand(True)
                application.set_ellipsize(Pango.EllipsizeMode.END)
                usage = label("", "numeric", xalign=1)
                row_content.append(application)
                row_content.append(usage)
                row.set_child(row_content)
                self.list_box.append(row)
                self.rows.append((row, application, usage))
            _, application, usage = self.rows[index]
            application.set_label(name)
            application.set_tooltip_text(name)
            usage.set_label(f"≈ {gib(size)}" if estimated else gib(size))
            usage.set_tooltip_text("部分进程使用估算值" if estimated else None)

        self.scroll.set_visible(bool(entries))
        self.caption.set_label(
            f"当前账户 · 每 {DETAIL_INTERVAL_SECONDS} 秒刷新" if entries else self.empty_text
        )


class UsageCard(Gtk.Box):
    def __init__(self, title, icon, style, available_label, empty_text):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        self.add_css_class("monitor-card")
        self.available_label = available_label

        heading = Gtk.Box(spacing=7)
        heading.append(Gtk.Image.new_from_icon_name(icon))
        name = label(title, "metric-title")
        name.set_hexpand(True)
        heading.append(name)
        self.percent = label("—", "metric-percent", xalign=1)
        heading.append(self.percent)
        self.append(heading)

        amounts = Gtk.Box(spacing=6)
        self.used = label("—", "metric-value")
        amounts.append(self.used)
        self.total = label("", "dim-label")
        self.total.set_valign(Gtk.Align.BASELINE)
        self.used.set_valign(Gtk.Align.BASELINE)
        amounts.append(self.total)
        self.available = label("", "dim-label", xalign=1)
        self.available.set_hexpand(True)
        self.available.set_valign(Gtk.Align.BASELINE)
        amounts.append(self.available)
        self.append(amounts)

        self.bar = Gtk.ProgressBar()
        self.bar.add_css_class("monitor-bar")
        self.bar.add_css_class(style)
        self.bar.update_property(
            [Gtk.AccessibleProperty.LABEL], [f"{title}使用比例"]
        )
        self.append(self.bar)
        self.details = AppUsageDetails(empty_text)
        self.append(self.details)

    def update(self, total, available):
        available = min(max(available, 0), total)
        used = total - available
        fraction = used / total if total else 0
        self.percent.set_label(f"{fraction:.1%}" if total else "未启用")
        self.used.set_label(gib(used))
        self.total.set_label(f"/ {gib(total)}")
        self.available.set_label(f"{self.available_label} {gib(available)}")
        self.bar.set_fraction(fraction)
        return fraction if total else None


class UsageHistory(Gtk.Widget):
    def __init__(self):
        super().__init__(hexpand=True)
        self.set_size_request(-1, 82)
        self.samples = deque(maxlen=HISTORY_SECONDS + 1)
        self.colors = [Gdk.RGBA(), Gdk.RGBA()]
        for color, value in zip(self.colors, (RAM_COLOR, SWAP_COLOR)):
            color.parse(value)
        self.stroke = Gsk.Stroke.new(2)
        self.stroke.set_line_cap(Gsk.LineCap.ROUND)
        self.stroke.set_line_join(Gsk.LineJoin.ROUND)
        self.update_property(
            [Gtk.AccessibleProperty.LABEL], ["最近一分钟的内存和 Swap 使用率"]
        )

    def append(self, ram, swap):
        self.samples.append((ram, swap))
        self.queue_draw()

    def do_snapshot(self, snapshot):
        left, right = 3, self.get_width() - 40
        top, bottom = 10, self.get_height() - 10
        if right <= left or bottom <= top:
            return

        line_color = self.get_color().copy()
        line_color.alpha = 0.17
        text_color = self.get_color().copy()
        text_color.alpha = 0.65
        for fraction, tick in ((1, "100%"), (0.5, "50%"), (0, "0%")):
            y = bottom - fraction * (bottom - top)
            snapshot.append_color(
                line_color, Graphene.Rect().init(left, y, right - left, 1)
            )
            layout = self.create_pango_layout(tick)
            layout.set_font_description(Pango.FontDescription.from_string("Sans 8"))
            _, text_height = layout.get_pixel_size()
            snapshot.save()
            snapshot.translate(Graphene.Point().init(right + 7, y - text_height / 2))
            snapshot.append_layout(layout, text_color)
            snapshot.restore()

        count = len(self.samples)
        for series, color in enumerate(self.colors):
            builder = Gsk.PathBuilder.new()
            last_point = None
            for index, sample in enumerate(self.samples):
                fraction = sample[series]
                if fraction is None:
                    last_point = None
                    continue
                x = right - (count - index - 1) * (right - left) / HISTORY_SECONDS
                y = bottom - fraction * (bottom - top)
                if last_point is None:
                    builder.move_to(x, y)
                else:
                    builder.line_to(x, y)
                last_point = x, y
            snapshot.append_stroke(builder.to_path(), self.stroke, color)
            if last_point is not None:
                dot = Gsk.PathBuilder.new()
                dot.add_circle(Graphene.Point().init(*last_point), 2.8)
                snapshot.append_fill(dot.to_path(), Gsk.FillRule.WINDING, color)


class MonitorWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="内存监视器", default_width=450, default_height=500)
        self.names = desktop_names()
        self.details_pending = False
        self.closed = False
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="内存监视器"))
        toolbar.add_top_bar(header)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        content.set_margin_top(13)
        content.set_margin_bottom(12)
        content.set_margin_start(14)
        content.set_margin_end(14)

        self.ram = UsageCard("物理内存", "computer-symbolic", "ram-bar", "可用", "当前没有可显示的应用")
        self.ram.bar.set_tooltip_text("使用量 = 总量 − 可用量（含可回收缓存）")
        self.swap = UsageCard("Swap 交换空间", "drive-harddisk-symbolic", "swap-bar", "剩余", "当前账户没有应用使用 Swap")
        for card in (self.ram, self.swap):
            card.details.connect("notify::expanded", self.on_details_toggled)
            content.append(card)

        chart_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        chart_card.add_css_class("monitor-card")
        chart_heading = Gtk.Box(spacing=10)
        chart_title = label("最近 60 秒", "metric-title")
        chart_title.set_hexpand(True)
        chart_heading.append(chart_title)
        for text, color in (("内存", RAM_COLOR), ("Swap", SWAP_COLOR)):
            legend = Gtk.Label()
            legend.set_markup(f'<span foreground="{color}">●</span> {text}')
            legend.add_css_class("caption")
            chart_heading.append(legend)
        chart_card.append(chart_heading)
        self.history = UsageHistory()
        chart_card.append(self.history)
        content.append(chart_card)

        self.status = label("", "caption", xalign=0.5)
        self.status.add_css_class("dim-label")
        content.append(self.status)
        scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
        )
        scroll.set_child(content)
        toolbar.set_content(scroll)
        self.set_content(toolbar)
        self.refresh()
        self.refresh_timer = GLib.timeout_add(1000, self.refresh)
        self.detail_timer = GLib.timeout_add_seconds(DETAIL_INTERVAL_SECONDS, self.request_details)
        self.connect("close-request", self.stop_refresh)

    def refresh(self):
        try:
            ram, swap = read_usage()
        except (OSError, KeyError, ValueError):
            self.history.append(None, None)
            self.status.set_label("读取失败 · 将自动重试")
        else:
            self.history.append(self.ram.update(*ram), self.swap.update(*swap))
            self.status.set_label(f"每秒刷新 · {datetime.now():%H:%M:%S}")
        return GLib.SOURCE_CONTINUE

    def on_details_toggled(self, expander, _property):
        if expander.get_expanded():
            self.request_details()

    def request_details(self):
        if not self.closed and not self.details_pending and (
            self.ram.details.get_expanded() or self.swap.details.get_expanded()
        ):
            self.details_pending = True
            Thread(target=self.collect_details, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def collect_details(self):
        try:
            apps = read_app_usage(APP_ID)
        except OSError:
            apps = None
        GLib.idle_add(self.show_details, apps)

    def show_details(self, apps):
        self.details_pending = False
        if not self.closed:
            for card, metric in ((self.ram, "ram"), (self.swap, "swap")):
                if card.details.get_expanded():
                    card.details.update(apps, metric, self.names)
        return GLib.SOURCE_REMOVE

    def stop_refresh(self, _window):
        self.closed = True
        GLib.source_remove(self.refresh_timer)
        GLib.source_remove(self.detail_timer)
        return False


class MemoryMonitor(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.connect("startup", self.load_style)

    def load_style(self, _app):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_activate(self):
        window = self.get_active_window() or MonitorWindow(self)
        window.present()


if __name__ == "__main__":
    raise SystemExit(MemoryMonitor().run())
