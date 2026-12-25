import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QEventLoop, QSize, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QDesktopServices, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (QApplication, QWidget, QFrame, QLabel, QPushButton, QLineEdit,
                               QVBoxLayout, QHBoxLayout, QScrollArea, QDialog, QFileDialog,
                               QMessageBox, QSizeGrip, QInputDialog, QMenu, QComboBox, QCheckBox, QPlainTextEdit, QProgressDialog, QGraphicsOpacityEffect)

import filecontain_core as core


class TitleBar(QFrame):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        self.window().toggle_max()


class FileContain(QWidget):
    def __init__(self):
        super().__init__()
        self.store = core.Store()
        self.view = ("home", None)
        self.selected = set()
        self.sort = next((k for k, v in core.SORTS.items() if v == self.store.config.get("sort")), "Date added")
        self.category = "All categories"
        self.tag = "All tags"
        self.visible_keys = []
        self.undo = None
        self.thumbs = {}
        self.shortcuts = []
        self.overlay = None
        self.setAcceptDrops(True)
        self.setWindowTitle(core.APP_NAME)
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.resize(1363, 764)
        self.apply_theme()
        self.build()
        for keys, slot in (("Ctrl+F", self.search.setFocus), ("Ctrl+N", self.new_project),
                           ("Ctrl+I", self.import_current), ("Esc", self.escape),
                           ("Space", self.preview_selected)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(slot)
            self.shortcuts.append(shortcut)

    def apply_theme(self):
        self.c = core.THEMES[self.store.config["theme"]]
        self.setStyleSheet("""
            QWidget {{ background:{bg}; color:{text}; font-family:'%s'; font-size:13px; }}
            #side, #side QWidget {{ background:{side}; }}
            #card, #card QLabel {{ background:{panel}; border-radius:10px; }}
            QLineEdit {{ background:{panel}; border:1px solid {line}; border-radius:8px; padding:6px 10px; }}
            QScrollArea {{ border:none; }}
            QPushButton {{ border:none; border-radius:6px; padding:10px 18px; background:{raised}; }}
            QPushButton#accent, #side QPushButton#accent {{ background:{accent}; color:{accent_text}; font-weight:bold; }}
            QPushButton#accent:hover, #side QPushButton#accent:hover {{ background:{accent_hover}; }}
            #side QPushButton {{ text-align:left; color:{muted}; background:{side}; padding:13px 15px; }}
            #side QPushButton#accent {{ text-align:center; }}
            #side QPushButton:hover, #side QPushButton:checked {{ background:{raised}; color:{text}; }}
            QMenu {{ background:{panel}; border:1px solid {line}; border-radius:8px; padding:6px; }}
            QMenu::item {{ padding:8px 24px; border-radius:6px; }}
            QMenu::item:selected {{ background:{raised}; }}
            QPushButton:hover {{ background:{line}; }}
            QPushButton::menu-indicator {{ width:0px; }}
        """.replace("%s", core.UI_FONT).format(**self.c))

    def build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = TitleBar()
        bar.setFixedHeight(44)
        top = QHBoxLayout(bar)
        top.setContentsMargins(16, 4, 8, 4)
        self.title_label = self.label(core.APP_NAME, 14, True)
        top.addWidget(self.title_label)
        top.addStretch()
        self.search = QLineEdit()
        self.search.setFixedWidth(400)
        self.search.textChanged.connect(lambda _: self.render())
        top.addWidget(self.search)
        top.addStretch()
        for text, slot in (("–", self.showMinimized), ("❐", self.toggle_max), ("×", self.close)):
            top.addWidget(self.button(text, slot))
        root.addWidget(bar)

        body = QHBoxLayout()
        body.setSpacing(0)
        root.addLayout(body)
        side = QFrame(objectName="side")
        side.setFixedWidth(235)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(13, 18, 13, 18)
        body.addWidget(side)
        self.area = QScrollArea(widgetResizable=True)
        body.addWidget(self.area)
        self.grip = QSizeGrip(self)
        self.shown_view = None
        self.render()

    def toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def label(self, text, size=13, bold=False, muted=False):
        item = QLabel(text)
        item.setTextFormat(Qt.PlainText)
        item.setStyleSheet(f"font-size:{size}px;font-weight:{'bold' if bold else 'normal'};"
                           f"color:{self.c['muted' if muted else 'text']};")
        return item

    def button(self, text, slot, accent=False):
        item = QPushButton(text)
        item.setCursor(Qt.PointingHandCursor)
        if accent:
            item.setObjectName("accent")
        item.clicked.connect(lambda _=False: slot())
        return item

    def go(self, kind, folder=None):
        self.view = (kind, folder)
        self.undo = None
        self.selected.clear()
        self.category, self.tag = "All categories", "All tags"
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.render()

    def clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    def render(self):
        projects = [(f, self.store.read_project(f)) for f in self.store.project_dirs()]
        user = self.store.config.get("user_name") or "You"
        kind, folder = self.view
        self.title_label.setStyleSheet(f"font-size:14px;font-weight:bold;color:{self.c['text']};")

        self.clear(self.side)
        self.side.addWidget(self.button("New project", self.new_project, True))
        for name in ("Home", "Projects", "Library", "Starred", "Tags", "Trash"):
            item = self.button(name, lambda k=name.lower(): self.go(k))
            item.setCheckable(True)
            item.setChecked(kind == name.lower())
            self.side.addWidget(item)
        self.side.addWidget(self.label("PROJECTS", 11, True, True))
        for path, meta in projects:
            self.side.addWidget(self.button(meta["name"], lambda p=path: self.go("project", p)))
        if not projects:
            self.side.addWidget(self.label("No projects yet", 11, muted=True))
        self.side.addStretch()
        self.side.addWidget(self.button("Settings", self.settings))
        self.side.addWidget(self.label(f"{user}  ·  v{core.APP_VERSION}", 11, muted=True))

        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(32, 24, 32, 24)
        head = QHBoxLayout()
        box.addLayout(head)
        query = self.search.text().strip().lower()
        meta = dict(projects).get(folder)
        title = "Search results" if query else meta["name"] if meta else \
             \
            f"Welcome back, {user}" if kind == "home" else kind.title()
        head.addWidget(self.label(title, 24, True))
        head.addStretch()
        if meta and not query:
            head.addWidget(self.button("Import files", lambda: self.import_files(folder), True))
            head.addWidget(self.button("Add folder", lambda: self.run(lambda: self.import_folder(folder))))
            head.addWidget(self.dropdown("Project  ⋯", (
                ("Export ZIP", lambda: self.run(lambda: self.export([(folder, meta["files"])]))),
                ("Rename", lambda: self.run(lambda: self.rename_project(folder))),
                ("Edit description", lambda: self.run(lambda: self.describe(folder))),
                ("Sync", lambda: self.run(lambda: self.store.sync_project(folder))),
                None,
                ("Delete project", lambda: self.run(lambda: self.delete_project(folder))))))
        elif kind == "trash" and not query:
            head.addWidget(self.button("Restore all", lambda: self.run(self.restore_all)))
            head.addWidget(self.button("Empty trash", lambda: self.run(self.empty_trash)))
        else:
            head.addWidget(self.button("New project", self.new_project, True))
            head.addWidget(self.dropdown("⋯", (
                ("Import ZIP", lambda: self.run(self.import_zip)),
                ("Export all", lambda: self.run(
                    lambda: self.export([(f, m["files"]) for f, m in projects]))))))
        files = [r for _, m in projects for r in m["files"]]
        total = sum(r["size"] for r in files)
        box.addWidget(self.label(f"{core.plural(len(projects), 'project')}  ·  "
                                 f"{core.plural(len(files), 'file')}  ·  {core.human_size(total)}", 12, muted=True))
        box.addSpacing(18)

        if meta and not query:
            extra = QHBoxLayout()
            box.addLayout(extra)
            extra.addWidget(self.label(meta.get("description") or "", 12, muted=True), 1)
        if self.undo:
            bar = QHBoxLayout()
            box.addLayout(bar)
            bar.addWidget(self.label("Moved to trash.", 12, muted=True), 1)
            bar.addWidget(self.button("Undo", lambda: self.run(self.run_undo), True))
        owners = {r["id"]: f for f, m in projects for r in m["files"]}
        if query or meta or kind in ("library", "starred"):
            shown = files if query or not meta else meta["files"]
            if kind == "starred" and not query:
                shown = [r for r in files if r["favorite"]]
            shown = [r for r in shown if query in r["name"].lower()]
            field = {"date": "imported_at", "type": "extension"}.get(core.SORTS[self.sort], core.SORTS[self.sort])
            shown = sorted(shown, key=lambda r: str(r[field]).lower() if field != "size" else r[field],
                           reverse=bool(self.store.config.get("sort_desc")))
            shown = [r for r in shown if self.category in ("All categories", r["category"])
                     and (self.tag == "All tags" or self.tag in r["tags"])]
            self.visible_keys = [(owners[r["id"]], r["id"]) for r in shown]
            tools = QHBoxLayout()
            box.addLayout(tools)
            order = QComboBox()
            order.addItems(list(core.SORTS))
            order.setCurrentText(self.sort)
            order.textActivated.connect(self.set_sort)
            tools.addWidget(order)
            tools.addWidget(self.button("↓" if self.store.config.get("sort_desc") else "↑", self.flip_sort))
            for attr, values in (("category", ["All categories", *core.CATEGORY_ORDER]),
                                 ("tag", ["All tags", *sorted({t for r in files for t in r["tags"]})])):
                combo = QComboBox()
                combo.addItems(values)
                combo.setCurrentText(getattr(self, attr))
                combo.textActivated.connect(lambda value, a=attr: self.set_filter(a, value))
                tools.addWidget(combo)
            tools.addStretch()
            tools.addWidget(self.dropdown("Selection  ⋯", (
                ("Select all", lambda: self.select_all([(owners[r["id"]], r["id"]) for r in shown])),
                ("Export selected", lambda: self.run(self.export_selected)),
                None,
                ("Delete selected", lambda: self.run(self.delete_selected)))))
            for rec in shown:
                self.row(box, owners[rec["id"]], rec)
            if not shown:
                self.card(box, "No files", "Nothing to show here yet.")
        elif kind == "tags":
            tags = sorted({t for r in files for t in r["tags"]})
            for tag in tags:
                box.addWidget(self.label(f"#{tag}", 16, True))
                for rec in files:
                    if tag in rec["tags"]:
                        self.row(box, owners[rec["id"]], rec)
            if not tags:
                self.card(box, "No tags", "Nothing to show here yet.")
        elif kind == "trash":
            items = self.store.list_trash()
            for item in items:
                self.trash_row(box, item)
            if not items:
                self.card(box, "Trash is empty", "Nothing to show here yet.")
        elif projects:
            for path, m in projects:
                self.card(box, m["name"], core.plural(len(m["files"]), "file"), lambda p=path: self.go("project", p),
                          remove=lambda p=path: self.run(lambda: self.delete_project(p)))
        else:
            self.card(box, "Start your first project",
                      "Projects keep related files together. Import, tag, preview and export them as a ZIP.",
                      self.new_project, "Create project")
        box.addStretch()
        old = self.area.takeWidget()
        if old:
            old.deleteLater()
        self.area.setWidget(page)
        if self.shown_view != self.view:
            self.shown_view = self.view
            self.fade(page)

    def card(self, box, title, text, slot=None, action="Open", remove=None):
        frame = QFrame(objectName="card")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(20, 16, 20, 16)
        inner.addWidget(self.label(title, 16, True), 0, Qt.AlignHCenter)
        inner.addWidget(self.label(text, 12, muted=True), 0, Qt.AlignHCenter)
        buttons = QHBoxLayout()
        buttons.addStretch()
        if slot:
            buttons.addWidget(self.button(action, slot, True))
        if remove:
            buttons.addWidget(self.button("Delete", remove))
        buttons.addStretch()
        inner.addLayout(buttons)
        box.addWidget(frame)

    def dropdown(self, text, entries):
        item = QPushButton(text)
        item.setCursor(Qt.PointingHandCursor)
        menu = QMenu(item)
        for entry in entries:
            if entry is None:
                menu.addSeparator()
            else:
                menu.addAction(entry[0]).triggered.connect(lambda _=False, slot=entry[1]: slot())
        item.setMenu(menu)
        return item

    def fade(self, page):
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", page)
        animation.setDuration(220)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.finished.connect(lambda: page.setGraphicsEffect(None))
        animation.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.grip.move(self.width() - self.grip.width(), self.height() - self.grip.height())
        self.place_overlay()
        self.grip.raise_()

    def row(self, box, folder, rec):
        frame = QFrame(objectName="card")
        line = QHBoxLayout(frame)
        line.setContentsMargins(16, 10, 10, 10)
        check = QCheckBox()
        key = (folder, rec["id"])
        check.setChecked(key in self.selected)
        check.toggled.connect(lambda on: self.selected.add(key) if on else self.selected.discard(key))
        line.addWidget(check)
        thumb = self.label("")
        thumb.setFixedSize(44, 44)
        thumb.setAlignment(Qt.AlignCenter)
        image = self.thumbnail(folder, rec)
        if image:
            thumb.setPixmap(image)
        else:
            thumb.setText(rec["extension"].lstrip(".").upper()[:4])
        line.addWidget(thumb)
        info = QVBoxLayout()
        star = "★ " if rec["favorite"] else ""
        info.addWidget(self.label(star + rec["name"], 14, True))
        tags = "".join(f"  #{t}" for t in rec["tags"])
        info.addWidget(self.label(f"{rec['category']}  ·  {core.human_size(rec['size'])}{tags}", 12, muted=True))
        line.addLayout(info, 1)
        line.addWidget(self.button("Preview", lambda: self.run(lambda: self.preview(folder, rec))))
        line.addWidget(self.button("Open", lambda: self.run(lambda: self.open_file(folder, rec))))
        line.addWidget(self.button(f"Notes ({len(rec['notes'])})", lambda: self.notes(folder, rec["id"])))
        more = QPushButton("⋯")
        menu = QMenu(more)
        for text, action in (("Unstar" if rec["favorite"] else "Star", self.toggle_star),
                             ("Rename", self.rename_file), ("Edit tags", self.edit_tags),
                             ("Delete", self.delete_file)):
            menu.addAction(text).triggered.connect(
                lambda _=False, a=action: self.run(lambda: a(folder, rec)))
        move = menu.addMenu("Move to")
        for category in core.CATEGORY_ORDER:
            move.addAction(category).triggered.connect(
                lambda _=False, c=category: self.run(lambda: self.store.move_records(folder, {rec["id"]}, c)))
        more.setMenu(menu)
        line.addWidget(more)
        box.addWidget(frame)

    def run(self, action):
        try:
            action()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, core.APP_NAME, str(exc))
        self.render()

    def open_file(self, folder, rec):
        if rec["extension"] == ".pdf":
            self.preview(folder, rec)
            return
        path = self.store.locate_record(folder, rec)
        if not path.exists():
            raise FileNotFoundError("The file is missing from the project folder.")
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def toggle_star(self, folder, rec):
        self.store.update_records(folder, {rec["id"]}, lambda r: r.update(favorite=not r["favorite"]))

    def rename_file(self, folder, rec):
        name, ok = QInputDialog.getText(self, "Rename", "File name", text=rec["name"])
        if ok:
            self.store.rename_record(folder, rec["id"], name)

    def edit_tags(self, folder, rec):
        text, ok = QInputDialog.getText(self, "Edit tags", "Tags separated by commas",
                                        text=", ".join(rec["tags"]))
        if ok:
            tags = core.split_tags(text)
            self.store.update_records(folder, {rec["id"]}, lambda r: r.update(tags=tags))

    def delete_file(self, folder, rec):
        if QMessageBox.question(self, "Delete", f"Move {rec['name']} to the trash?") == QMessageBox.Yes:
            removed = self.store.remove_records(folder, {rec["id"]})
            self.undo = lambda: self.store.restore_records(folder, removed)

    def notes(self, folder, record_id):
        dialog = QDialog(self)
        dialog.setWindowTitle("Notes")
        dialog.resize(440, 320)
        form = QVBoxLayout(dialog)
        entries = QVBoxLayout()
        form.addLayout(entries)
        form.addStretch()
        entry = QLineEdit(placeholderText="Write a note")
        form.addWidget(entry)

        def fill():
            self.clear(entries)
            rec = self.store.get_record(folder, record_id)
            for note in rec["notes"] if rec else []:
                holder = QFrame(objectName="card")
                line = QHBoxLayout(holder)
                text = self.label(f"{note['author']}  ·  {core.fmt_datetime(note['created_at'])}\n{note['text']}", 12)
                text.setWordWrap(True)
                line.addWidget(text, 1)
                line.addWidget(self.button("×", lambda i=note["id"]: remove(i)))
                entries.addWidget(holder)

        def remove(note_id):
            self.store.delete_note(folder, record_id, note_id)
            fill()

        def add():
            if entry.text().strip():
                self.store.add_note(folder, record_id, self.store.config.get("user_name") or "You", entry.text())
                entry.clear()
                fill()

        form.addWidget(self.button("Add note", add, True))
        fill()
        dialog.exec()
        self.render()

    def trash_row(self, box, item):
        frame = QFrame(objectName="card")
        line = QHBoxLayout(frame)
        line.addWidget(self.label(f"{item['label']}  ·  {item['kind']}", 13, True), 1)
        line.addWidget(self.button("Restore", lambda: self.run(lambda: self.store.restore_trash_item(item))))
        line.addWidget(self.button("Delete forever", lambda: self.run(
            lambda: self.confirm(f"Delete {item['label']} forever?") and self.store.delete_trash_item(item))))
        box.addWidget(frame)

    def confirm(self, text):
        return QMessageBox.question(self, core.APP_NAME, text) == QMessageBox.Yes

    def empty_trash(self):
        if self.confirm("Permanently delete everything in the trash?"):
            self.store.empty_trash()
            self.undo = None

    def rename_project(self, folder):
        name, ok = QInputDialog.getText(self, "Rename project", "Project name",
                                        text=self.store.read_project(folder)["name"])
        if ok:
            self.view = ("project", self.store.rename_project(folder, name))

    def delete_project(self, folder):
        if self.confirm("Move this project to the trash?"):
            trashed = self.store.trash_project(folder)
            self.undo = lambda: self.store.restore_project(trashed)
            self.view = ("projects", None)

    def export(self, groups):
        path, _ = QFileDialog.getSaveFileName(self, "Export ZIP", "export.zip", "ZIP (*.zip)")
        if not path:
            return
        password, ok = QInputDialog.getText(self, "Export ZIP", "Password (leave empty for none)", QLineEdit.Password)
        if ok:
            self.progress("Exporting", lambda report: self.store.export_zip(
                Path(path), groups, include_manifest=self.store.config.get("export_manifest", True),
                progress=report, password=password or None))
            QMessageBox.information(self, core.APP_NAME, "Export complete.")

    def import_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import ZIP", "", "ZIP (*.zip)")
        if not path:
            return
        password = None
        if self.store.zip_is_protected(Path(path)):
            password, ok = QInputDialog.getText(self, "Import ZIP", "Password", QLineEdit.Password)
            if not ok:
                return
        self.progress("Importing ZIP", lambda report: self.store.import_zip(Path(path), report, password))

    def settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Settings")
        form = QVBoxLayout(dialog)
        name = QLineEdit(self.store.config.get("user_name") or "", placeholderText="Your name")
        theme = QComboBox()
        theme.addItems(list(core.THEMES))
        theme.setCurrentText(self.store.config["theme"])
        form.addWidget(name)
        form.addWidget(theme)
        manifest = QCheckBox("Include manifest in ZIP exports")
        manifest.setChecked(bool(self.store.config.get("export_manifest", True)))
        form.addWidget(manifest)
        form.addWidget(self.label("Storage", 16, True))
        form.addWidget(self.label(f"{core.BASE_DIR}  ·  {core.DATA_MODE}", 12, muted=True))
        form.addWidget(self.button("Open data folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(core.BASE_DIR)))))
        form.addWidget(self.button("Export all", lambda: self.run(lambda: self.export(
            [(f, self.store.read_project(f)["files"]) for f in self.store.project_dirs()]))))
        trash = self.label(f"{core.human_size(self.store.trash_size())} in trash", 12, muted=True)
        form.addWidget(trash)
        form.addWidget(self.button("Empty trash", lambda: (
            self.run(self.empty_trash), trash.setText(f"{core.human_size(self.store.trash_size())} in trash"))))
        form.addWidget(self.button("Save", dialog.accept, True))
        if dialog.exec():
            self.store.set(user_name=name.text().strip(), theme=theme.currentText(), export_manifest=manifest.isChecked())
            self.apply_theme()
            self.render()

    def set_sort(self, label):
        self.sort = label
        self.store.set(sort=core.SORTS[label])
        self.render()

    def select_all(self, keys):
        self.selected = set(keys)
        self.render()

    def grouped(self):
        groups = {}
        for folder, record_id in self.selected:
            groups.setdefault(folder, set()).add(record_id)
        return groups

    def export_selected(self):
        if self.selected:
            self.export([(f, [r for r in self.store.read_project(f)["files"] if r["id"] in ids])
                         for f, ids in self.grouped().items()])

    def delete_selected(self):
        if self.selected and self.confirm(f"Move {len(self.selected)} selected to the trash?"):
            done = [(f, self.store.remove_records(f, ids)) for f, ids in self.grouped().items()]
            self.undo = lambda: [self.store.restore_records(f, removed) for f, removed in done]
            self.selected.clear()

    def preview(self, folder, rec):
        path = self.store.locate_record(folder, rec)
        if not path.exists():
            raise FileNotFoundError("The file is missing from the project folder.")
        dialog = QDialog(self)
        dialog.setWindowTitle(rec["name"])
        dialog.resize(800, 600)
        layout = QVBoxLayout(dialog)
        image = QPixmap(str(path))
        if rec["extension"] == ".pdf":
            document = QPdfDocument(dialog)
            document.load(str(path))
            view = QPdfView(dialog)
            view.setDocument(document)
            view.setPageMode(QPdfView.PageMode.MultiPage)
            view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        elif not image.isNull():
            view = self.label("")
            view.setAlignment(Qt.AlignCenter)
            view.setPixmap(image.scaled(760, 560, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        elif rec["extension"] in core.TEXT_EXTS:
            with open(path, "rb") as handle:
                text = handle.read(200000).decode("utf-8", "replace")
            view = QPlainTextEdit(text)
            view.setReadOnly(True)
        else:
            view = self.label("No preview available for this file.")
        layout.addWidget(view)
        index = self.visible_keys.index((folder, rec["id"])) if (folder, rec["id"]) in self.visible_keys else None
        step = []
        for keys, delta in (("Left", -1), ("Right", 1)):
            QShortcut(QKeySequence(keys), dialog).activated.connect(
                lambda d=delta: (step.append(d), dialog.accept()))
        dialog.exec()
        if step and index is not None:
            other, record_id = self.visible_keys[(index + step[0]) % len(self.visible_keys)]
            self.preview(other, self.store.get_record(other, record_id))

    def preview_selected(self):
        keys = [k for k in self.visible_keys if k in self.selected]
        if keys:
            folder, record_id = keys[0]
            self.run(lambda: self.preview(folder, self.store.get_record(folder, record_id)))

    def progress(self, title, work):
        dialog = QProgressDialog(title, "", 0, 0, self)
        dialog.setCancelButton(None)
        dialog.setWindowModality(Qt.ApplicationModal)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.closeEvent = lambda event: event.ignore()
        dialog.reject = lambda: None
        dialog.show()
        state = {"done": 0, "total": 0}

        def report(done, total):
            state.update(done=done, total=total)

        def job():
            try:
                state["result"] = work(report)
            except Exception as exc:
                state["error"] = exc

        worker = threading.Thread(target=job)
        worker.start()
        while worker.is_alive():
            dialog.setMaximum(state["total"])
            dialog.setValue(state["done"])
            QApplication.processEvents(QEventLoop.AllEvents, 50)
            worker.join(0.03)
        dialog.hide()
        dialog.deleteLater()
        if "error" in state:
            raise ValueError(str(state["error"]))
        return state["result"]

    def import_into(self, folder, sources):
        result = self.progress("Importing", lambda report: self.store.import_paths(folder, sources, report))
        message = f"Imported {core.plural(len(result['imported']), 'file')}"
        if result["duplicates"]:
            message += f"\nSkipped {core.plural(len(result['duplicates']), 'duplicate')}"
        if result["errors"]:
            message += f"\n{len(result['errors'])} failed: {result['errors'][0]}"
        QMessageBox.information(self, core.APP_NAME, message)

    def run_undo(self):
        action, self.undo = self.undo, None
        if action:
            action()

    def restore_all(self):
        for item in self.store.list_trash():
            self.store.restore_trash_item(item)
        self.undo = None

    def thumbnail(self, folder, rec):
        try:
            path = self.store.locate_record(folder, rec)
            key = (str(path), path.stat().st_mtime_ns)
        except (ValueError, OSError):
            return None
        if key not in self.thumbs:
            image = None
            if rec["extension"] == ".pdf":
                document = QPdfDocument(self)
                document.load(str(path))
                if document.pageCount():
                    image = document.render(0, QSize(34, 44))
                document.close()
                document.deleteLater()
            else:
                reader = QImageReader(str(path))
                size = reader.size()
                if size.isValid():
                    reader.setScaledSize(size.scaled(44, 44, Qt.KeepAspectRatio))
                    image = reader.read()
            self.thumbs[key] = None if image is None or image.isNull() else QPixmap.fromImage(image)
        return self.thumbs[key]

    def flip_sort(self):
        self.store.set(sort_desc=not self.store.config.get("sort_desc"))
        self.render()

    def set_filter(self, attr, value):
        setattr(self, attr, value)
        self.selected.clear()
        self.render()

    def describe(self, folder):
        text, ok = QInputDialog.getText(self, "Description", "Project description",
                                        text=self.store.read_project(folder).get("description", ""))
        if ok:
            self.store.set_description(folder, text)

    def import_folder(self, folder):
        path = QFileDialog.getExistingDirectory(self, "Add folder")
        if path:
            self.import_into(folder, [Path(path)])

    def import_current(self):
        if self.view[0] == "project":
            self.import_files(self.view[1])

    def escape(self):
        self.search.clear()
        self.selected.clear()
        self.render()

    def dragEnterEvent(self, event):
        if self.view[0] == "project" and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths and self.view[0] == "project":
            self.run(lambda: self.import_into(self.view[1], paths))

    def welcome(self):
        if core.DATA_MODE == "source, local folder" and (core.SHARED_DIR / "PROJECTS").is_dir():
            QMessageBox.information(self, core.APP_NAME, "Two data folders exist: this run uses its own local "
                                    "folder, the installed app uses another. See Settings, Storage.")
        if not self.store.config.get("onboarded"):
            self.show_welcome()

    def show_welcome(self, typed=None):
        if self.overlay:
            self.overlay.hide()
            self.overlay.deleteLater()
        if typed is None:
            typed = self.store.config.get("user_name", "")
        self.search.hide()
        for shortcut in self.shortcuts:
            shortcut.setEnabled(False)
        self.overlay = QFrame(self)
        outer = QVBoxLayout(self.overlay)
        wrap = QWidget()
        wrap.setFixedWidth(380)
        outer.addWidget(wrap, 0, Qt.AlignCenter)
        form = QVBoxLayout(wrap)
        form.setContentsMargins(0, 0, 0, 0)
        for text, size, bold, muted, gap in (
                ("Welcome to FileContain", 28, True, False, 10),
                ("A calm home for your project files.\nTwo quick questions and you're in.", 14, False, True, 36)):
            item = self.label(text, size, bold, muted)
            item.setAlignment(Qt.AlignCenter)
            form.addWidget(item)
            form.addSpacing(gap)
        form.addWidget(self.label("WHAT SHOULD WE CALL YOU?", 10, True, True))
        name = QLineEdit(typed, placeholderText="Your name")
        name.setFixedHeight(44)
        name.setMaxLength(32)
        form.addWidget(name)
        form.addSpacing(20)
        form.addWidget(self.label("THEME", 10, True, True))
        themes = QHBoxLayout()
        form.addLayout(themes)
        for theme in ("dark", "light"):
            choose = self.button(theme.capitalize(), lambda t=theme: self.choose_theme(t, name.text()),
                                 self.store.config["theme"] == theme)
            themes.addWidget(choose)
        form.addSpacing(26)

        def finish():
            value = name.text().strip()
            if not value:
                name.setStyleSheet(f"border:1px solid {self.c.get('danger', '#e5484d')};")
                name.setFocus()
                return
            self.store.set(user_name=value, onboarded=True)
            self.overlay.hide()
            self.overlay.deleteLater()
            self.overlay = None
            self.search.show()
            for shortcut in self.shortcuts:
                shortcut.setEnabled(True)
            self.go("home")

        name.returnPressed.connect(finish)
        form.addWidget(self.button("Continue", finish, True))
        self.place_overlay()
        self.overlay.show()
        self.overlay.raise_()
        name.setFocus()
        self.fade(wrap)

    def choose_theme(self, theme, typed):
        self.store.set(theme=theme)
        self.apply_theme()
        self.render()
        self.show_welcome(typed)

    def place_overlay(self):
        if self.overlay:
            self.overlay.setGeometry(0, 44, self.width(), self.height() - 44)

    def new_project(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("New project")
        form = QVBoxLayout(dialog)
        name = QLineEdit(placeholderText="Project name")
        description = QLineEdit(placeholderText="Description (optional)")
        form.addWidget(name)
        form.addWidget(description)
        form.addWidget(self.button("Create project", dialog.accept, True))
        if dialog.exec():
            try:
                self.go("project", self.store.create_project(name.text(), description.text()))
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, core.APP_NAME, str(exc))

    def import_files(self, folder):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import files")
        if paths:
            try:
                self.import_into(folder, [Path(p) for p in paths])
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, core.APP_NAME, str(exc))
            self.render()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FileContain()
    window.show()
    window.welcome()
    sys.exit(app.exec())
