import sys
import pyodbc
from PyQt5.QtWidgets import (
    QApplication, QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QLineEdit, QPushButton, QProgressBar, QFormLayout, QMessageBox,
    QTableWidget, QTableWidgetItem, QInputDialog, QComboBox,
    QGraphicsBlurEffect, QGraphicsScene, QGraphicsPixmapItem
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import (
    QPixmap, QFont, QIcon, QColor, QImage, QPainter,
    QPainterPath, QPen, QBrush, QLinearGradient, QRegion
)
from PyQt5.QtWidgets import QGraphicsDropShadowEffect
import json
import hashlib
import os
import random
from sql_config_dialog import SQLConfigDialog
from database_utils import get_database_settings

class GlassCard(QWidget):
    """A visual-only glassmorphism card with rounded corners and optional top notch.

    This widget does not change business logic; it only paints a glass effect
    background. Child layouts and widgets can be added as usual.
    """
    def __init__(self, parent=None, radius: int = 32, notch: bool = False,
                 notch_size=(220, 110), notch_offset_y: int = 18, notch_radius: int = 18):
        super().__init__(parent)
        self._radius = radius
        self._notch = notch
        self._notch_w, self._notch_h = notch_size
        self._notch_y = notch_offset_y
        self._notch_radius = notch_radius
        try:
            self.setAttribute(Qt.WA_TranslucentBackground)
        except Exception:
            pass

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        # Main outer rounded rectangle (kept for border drawing)
        outer_path = QPainterPath()
        outer_path.addRoundedRect(0, 0, self.width(), self.height(), self._radius, self._radius)

        # Optional rounded-rectangle notch (cutout) at top center
        fill_path = QPainterPath(outer_path)
        if self._notch:
            notch_x = (self.width() - self._notch_w) / 2
            notch_y = max(0, self._notch_y)
            notch_path = QPainterPath()
            notch_path.addRoundedRect(notch_x, notch_y, self._notch_w, self._notch_h,
                                      self._notch_radius, self._notch_radius)
            # Subtract notch only for fill; border will use only outer_path (no inner edge)
            fill_path = fill_path.subtracted(notch_path)

        # Semi-transparent glass fill
        fill_grad = QLinearGradient(0, 0, self.width(), self.height())
        fill_grad.setColorAt(0.0, QColor(255, 255, 255, 28))
        fill_grad.setColorAt(1.0, QColor(255, 255, 255, 46))
        p.fillPath(fill_path, QBrush(fill_grad))

        # Subtle shiny border only on the outer edge (no inner cutout border)
        pen = QPen()
        pen.setWidth(1)
        border_grad = QLinearGradient(0, 0, self.width(), self.height())
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 180))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 120))
        pen.setBrush(QBrush(border_grad))
        p.setPen(pen)
        p.drawPath(outer_path)

        # Hairline inner border for the notch cutout
        if self._notch:
            notch_x = (self.width() - self._notch_w) / 2
            notch_y = max(0, self._notch_y)
            notch_path_stroke = QPainterPath()
            notch_path_stroke.addRoundedRect(notch_x, notch_y, self._notch_w, self._notch_h,
                                             self._notch_radius, self._notch_radius)
            inner_pen = QPen(QColor(255, 255, 255, 110))  # subtle
            inner_pen.setWidth(1)  # hairline
            p.setPen(inner_pen)
            p.drawPath(notch_path_stroke)

        p.end()


class LoginDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.user_info = None

        self.setWindowTitle("Login")
        # Give this dialog a unique object name so styles don't bleed into other dialogs
        self.setObjectName("LoginDialog")
        self.setMinimumSize(520, 420)
        self._apply_window_icon()
        self.init_ui()
        self.apply_styles()

    def showEvent(self, event):
        super().showEvent(event)
        try:
            self.showFullScreen()
        except Exception:
            self.showMaximized()

    def _apply_window_icon(self):
        try:
            candidates = [
                'hyundaiSymbol.png', 'HyundaiSymbol.png', 'HyundaiSymbol.jpg',
                'hyundaiSymbol.png', 'adisoft_logo.png', 'adisoft_logo.jpg'
            ]
            for name in candidates:
                if os.path.exists(name):
                    self.setWindowIcon(QIcon(name))
                    break
        except Exception:
            pass

    def init_ui(self):
        # Background image and overlay to simulate the frosted glass UI
        self._bg_label = QLabel(self)
        self._bg_label.setObjectName("BgImage")
        # Let clicks pass through the background widgets
        try:
            self._bg_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        except Exception:
            pass
        self._overlay = QLabel(self)
        self._overlay.setObjectName("BgOverlay")
        try:
            self._overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        except Exception:
            pass
        self._set_background_image()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 12, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addStretch()
        # Keep header minimal (no logos at top)
        root.addLayout(header)

        # Center column with Hyundai logo and title above the glass card (moved slightly up)
        center_col = QVBoxLayout()
        center_col.setSpacing(12)
        center_col.setAlignment(Qt.AlignHCenter)

        self.hyundai_logo = QLabel()
        self.hyundai_logo.setObjectName("HyundaiLogo")
        self._load_logo_into_label(self.hyundai_logo, [
            'HyundaiSymbol.png', 'hyundaiSymbol.png', 'HyundaiSymbol.jpg',
            'hyundai_logo.png', 'hyundai.png', 'hyundai.jpg'
        ], height=110)
        center_col.addWidget(self.hyundai_logo, 0, Qt.AlignHCenter)

        self.title_label = QLabel("Welcome back!")
        self.title_label.setObjectName("TitleLabel")
        self.title_label.setAlignment(Qt.AlignCenter)
        # Wrap title in a container that will match the card width
        self.title_wrap = QWidget()
        tw = QHBoxLayout(self.title_wrap)
        tw.setContentsMargins(0, 0, 0, 0)
        tw.addWidget(self.title_label, 0, Qt.AlignCenter)
        # Position the title horizontally to align with the card's left-shift
        title_row = QHBoxLayout()
        title_row.addStretch()              # left
        title_row.addWidget(self.title_wrap)
        title_row.addStretch()              # right
        # Use same stretch weights as card_row to align positions visually
        title_row.setStretch(0, 1)
        title_row.setStretch(2, 3)
        center_col.addLayout(title_row)

        # Use a glass-styled card without altering any logic
        # Enlarge notch to host the Hyundai logo comfortably
        self.card = GlassCard(radius=32, notch=True, notch_size=(220, 140), notch_offset_y=55, notch_radius=22)
        self.card.setObjectName("Card")
        # Make the card larger (wider and taller) while keeping vertical rounded rectangle shape
        self.card.setFixedWidth(560)
        self.card.setMinimumHeight(640)
        # Initially match the title wrapper width to the card so it's aligned from the start
        try:
            self.title_wrap.setFixedWidth(self.card.width())
        except Exception:
            pass
        card = QVBoxLayout(self.card)
        # Padding inside the card (smaller top so title can sit above the notch)
        card.setContentsMargins(36, 8, 36, 48)
        card.setSpacing(16)
        # Place the title at the very top inside the card, so it's above the notch cutout
        try:
            if hasattr(self, 'title_label'):
                self.title_label.setParent(self.card)
                self.title_label.setAlignment(Qt.AlignCenter)
                card.addWidget(self.title_label, 0, Qt.AlignHCenter)
        except Exception:
            pass
        # Spacers to keep the title above the notch and push other content below the notch
        try:
            notch_top = int(getattr(self.card, '_notch_y', 10))
            notch_h = int(getattr(self.card, '_notch_h', 120))
            # Space between title bottom and notch top
            gap_above_notch = 8
            title_h = 24
            try:
                if hasattr(self, 'title_label') and self.title_label is not None:
                    fm = self.title_label.fontMetrics()
                    title_h = fm.height()
            except Exception:
                pass
            space_to_top_of_notch = max(0, notch_top - gap_above_notch - title_h)
            card.addSpacing(space_to_top_of_notch)
            # Push remaining content below the notch
            gap_below_notch = 12
            card.addSpacing(notch_h + gap_below_notch)
        except Exception:
            card.addSpacing(160)
        # Hide the outer title wrapper row to avoid duplicate spacing
        try:
            if hasattr(self, 'title_wrap'):
                self.title_wrap.setVisible(False)
        except Exception:
            pass
        # Add an underlay label inside the card to show blurred background crop
        self._card_bg = QLabel(self.card)
        self._card_bg.setObjectName("CardUnderlay")
        try:
            self._card_bg.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        except Exception:
            pass
        self._card_bg.setScaledContents(True)
        self._card_bg.lower()
        # Show underlay to provide true blur-glass background (will be masked)
        self._card_bg.setVisible(True)

        # Remove any drop shadow on the card (flat glass look)
        try:
            self.card.setGraphicsEffect(None)
        except Exception:
            pass

        form_layout = QFormLayout()
        # Let input fields grow to fill the card width
        form_layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form_layout.setLabelAlignment(Qt.AlignRight)
        self.username_entry = QLineEdit()
        self.username_entry.setPlaceholderText("Enter your username")
        # Ensure rounded inputs visually fit the card height
        try:
            self.username_entry.setMinimumHeight(46)
        except Exception:
            pass
        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        try:
            self.password_entry.setMinimumHeight(46)
        except Exception:
            pass
        self.password_entry.setPlaceholderText("Enter your password")
        username_label = QLabel("Username:")
        username_label.setObjectName("FormLabel")
        password_label = QLabel("Password:")
        password_label.setObjectName("FormLabel")
        form_layout.addRow(username_label, self.username_entry)
        form_layout.addRow(password_label, self.password_entry)
        card.addLayout(form_layout)

        # # Forgot password link under inputs
        # self.forgot_label = QLabel('<a href="#">Forgot Password?</a>')
        # self.forgot_label.setObjectName("ForgotLabel")
        # self.forgot_label.setTextFormat(Qt.RichText)
        # self.forgot_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        # self.forgot_label.setOpenExternalLinks(False)
        # self.forgot_label.linkActivated.connect(self._on_forgot_password)
        # card.addWidget(self.forgot_label, 0, Qt.AlignLeft)

        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setObjectName("StatusLabel")
        card.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setObjectName("ProgressBar")
        card.addWidget(self.progress_bar)

        # Vertical action stack to match target structure
        self.login_btn = QPushButton("Log in")
        self.login_btn.setObjectName("Primary")
        self.login_btn.setMinimumHeight(38)
        card.addWidget(self.login_btn)





        # Secondary row with optional actions at the very end
        secondary_row = QHBoxLayout()
        self.fingerprint_btn = QPushButton("Fingerprint Login")
        self.fingerprint_btn.setObjectName("Secondary")
        self.register_btn = QPushButton("Register User")
        self.register_btn.setObjectName("Success")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("Ghost")
        secondary_row.addWidget(self.fingerprint_btn)
        secondary_row.addStretch()
        secondary_row.addWidget(self.register_btn)
        secondary_row.addWidget(self.cancel_btn)
        card.addLayout(secondary_row)

        # Put card centered
        card_row = QHBoxLayout()
        card_row.addStretch()              # left
        card_row.addWidget(self.card)
        card_row.addStretch()              # right
        card_row.setStretch(0, 1)          # left stretch factor
        card_row.setStretch(2, 3)          # right stretch factor larger => pushes card left
        center_col.addLayout(card_row)

        # Vertically center the center column (logo + card)
        root.addStretch()
        root.addLayout(center_col)
        root.addStretch()

        # Footer with Adisoft branding at bottom-right (fixed at bottom)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch()
        self.adisoft_text = QLabel("Software Developer")
        self.adisoft_text.setObjectName("AdisoftText")
        footer.addWidget(self.adisoft_text, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.adisoft_logo = QLabel()
        self.adisoft_logo.setObjectName("AdisoftLogo")
        self._load_logo_into_label(self.adisoft_logo, [
            'adisoft_logo.png', 'adisoft.png', 'adisoft.jpg', 's4.jpg'
        ], height=60)
        footer.addWidget(self.adisoft_logo, 0, Qt.AlignRight | Qt.AlignVCenter)
        root.addLayout(footer)

        # Ensure background widgets stay behind everything, with overlay above bg
        try:
            self._bg_label.lower()
            self._overlay.lower()   # keep overlay above bg via z-order in resizeEvent
        except Exception:
            pass

        # Move Hyundai logo inside the glass card notch
        try:
            center_col.removeWidget(self.hyundai_logo)
        except Exception:
            pass
        try:
            self.hyundai_logo.setParent(self.card)
            self.hyundai_logo.setScaledContents(True)
            self.hyundai_logo.setFixedSize(100, 100)
            self.hyundai_logo.raise_()
            # Ensure no shadow/effect on the logo as well
            try:
                self.hyundai_logo.setGraphicsEffect(None)
            except Exception:
                pass
        except Exception:
            pass

        self.login_btn.clicked.connect(self.try_login)
        self.fingerprint_btn.clicked.connect(self.try_fingerprint_login)
        self.register_btn.clicked.connect(self.show_registration_dialog)
        self.cancel_btn.clicked.connect(self.reject)
        self.username_entry.returnPressed.connect(self.try_login)
        self.password_entry.returnPressed.connect(self.try_login)

        self.username_entry.setFocus()

    def _load_logo_into_label(self, label: QLabel, candidates, height=72):
        try:
            pix = None
            for name in candidates:
                if os.path.exists(name):
                    pix = QPixmap(name)
                    break
            if pix is None:
                label.setText("")
                label.setFixedSize(1, 1)
                return
            scaled = pix.scaledToHeight(height, Qt.SmoothTransformation)
            label.setPixmap(scaled)
            label.setMinimumSize(scaled.size())
        except Exception:
            label.setText("")

    def apply_styles(self):
        self.setStyleSheet(
            """
            /* Scope all styles to only this dialog */
            QDialog#LoginDialog { background: transparent; }

            /* Background image and ultra-light overlay to keep image fully visible */
            QDialog#LoginDialog QLabel#BgImage { background: #000; }
            QDialog#LoginDialog QLabel#BgOverlay { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                 stop:0 rgba(10,16,26,0.04), stop:1 rgba(20,30,46,0.08)); }

            /* Titles and text in light-on-dark theme */
            QDialog#LoginDialog QLabel#TitleLabel { color: #e6f0ff; font-size: 28px; font-weight: 800; letter-spacing: 0.4px; }
            QDialog#LoginDialog QLabel#AdisoftText { color: #cbd5e1; font-size: 11px; padding-right: 6px; }
            QDialog#LoginDialog QLabel#SubtitleLabel { color: #c7d2fe; font-size: 12px; }
            QDialog#LoginDialog QLabel#StatusLabel { color: #fecaca; font-size: 12px; }
            QDialog#LoginDialog QLabel#FormLabel { color: #e2e8f0; font-size: 16px; font-weight: 600; letter-spacing: 0.2px; }
            QDialog#LoginDialog QLabel#ForgotLabel, QDialog#LoginDialog QLabel#SignupLabel { color: #cfe0ff; }
            QDialog#LoginDialog QLabel#ForgotLabel:hover, QDialog#LoginDialog QLabel#SignupLabel:hover { color: #ffffff; }

            /* Card: let custom painter draw the glass; keep only rounding */
            QDialog#LoginDialog QWidget#Card {
                background: transparent;
                border: none;
                border-radius: 32px;
            }

            /* Card underlay: ensure corners visually match and add a faint inner wash */
            QDialog#LoginDialog QLabel#CardUnderlay {
                border-radius: 32px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                              stop:0 rgba(255,255,255,0.06), stop:1 rgba(255,255,255,0.04));
            }

            /* Inputs: rounded, comfortable height, clear focus */
            QDialog#LoginDialog QLineEdit {
                background: rgba(255,255,255,0.94);
                color: #0f172a;
                border: 1px solid rgba(0,0,0,0.14);
                border-radius: 24px;
                padding: 12px 16px;
                min-height: 44px;
                font-size: 15px;
                selection-background-color: #93c5fd;
                selection-color: #0b1628;
            }
            QDialog#LoginDialog QLineEdit:focus {
                border: 1px solid #60a5fa;
                background: rgba(255,255,255,0.98);
            }
            QDialog#LoginDialog QLineEdit::placeholder { color: #64748b; }

            /* Safe defaults for any untagged buttons inside LoginDialog */
            QDialog#LoginDialog QPushButton {
                background: rgba(255,255,255,0.92);
                color: #111827;
                border: 1px solid rgba(0,0,0,0.12);
                border-radius: 24px;
                padding: 10px 18px;
                min-height: 44px;
            }
            QDialog#LoginDialog QPushButton:hover { background: rgba(255,255,255,0.98); }
            QDialog#LoginDialog QPushButton:pressed { background: rgba(0,0,0,0.04); }

            /* Named variants */
            QDialog#LoginDialog QPushButton#Primary { background: #0f766e; color: #ffffff; border: 1px solid #0d9488; border-radius: 28px; padding: 12px 20px; font-weight: 600; }
            QDialog#LoginDialog QPushButton#Primary:hover { background: #0d8b82; }
            QDialog#LoginDialog QPushButton#Primary:pressed { background: #0b6b63; }

            QDialog#LoginDialog QPushButton#Secondary { background-color: rgba(255,255,255,0.16); color: #ffffff; border: 1px solid rgba(255,255,255,0.28); border-radius: 28px; padding: 12px 20px; font-weight: 600; }
            QDialog#LoginDialog QPushButton#Secondary:hover { background-color: rgba(255,255,255,0.22); }
            QDialog#LoginDialog QPushButton#Secondary:pressed { background-color: rgba(2,6,23,0.28); }

            QDialog#LoginDialog QPushButton#Success { background-color: #10b981; color: #ffffff; border: 1px solid #059669; border-radius: 28px; padding: 12px 20px; font-weight: 600; }
            QDialog#LoginDialog QPushButton#Success:hover { background-color: #0fb07a; }
            QDialog#LoginDialog QPushButton#Success:pressed { background-color: #0a8e63; }

            QDialog#LoginDialog QPushButton#Ghost { background-color: transparent; color: #ffffff; border: 1px solid rgba(255,255,255,0.35); border-radius: 28px; padding: 12px 20px; font-weight: 600; }
            QDialog#LoginDialog QPushButton#Ghost:hover { background-color: rgba(255,255,255,0.08); }
            QDialog#LoginDialog QPushButton#Ghost:pressed { background-color: rgba(2,6,23,0.28); }
            """
        )

    def _set_background_image(self):
        """Load and set a background image into `_bg_label`, storing original for resizes."""
        try:
            candidates = [
                's2.png', 'plant_layou.png', 's2.png', 's2.png',
                'HyundaiSymbol.png', 'hyundaiSymbol.png', 'adisoft_logo.png'
            ]
            self._bg_original = None
            for name in candidates:
                if os.path.exists(name):
                    pix = QPixmap(name)
                    if not pix.isNull():
                        self._bg_original = pix
                        break
            if self._bg_original:
                self._update_background_pixmap()
        except Exception:
            pass

    def _update_background_pixmap(self):
        """Rescale original background to window size and set to `_bg_label`."""
        try:
            if getattr(self, '_bg_original', None):
                scaled = self._bg_original.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                self._bg_label.setPixmap(scaled)
        except Exception:
            pass

    def _apply_blur(self, pix: QPixmap, radius: int = 12) -> QPixmap:
        """Return a blurred copy of QPixmap using QGraphicsBlurEffect."""
        try:
            scene = QGraphicsScene()
            item = QGraphicsPixmapItem(pix)
            blur = QGraphicsBlurEffect()
            blur.setBlurRadius(radius)
            item.setGraphicsEffect(blur)
            scene.addItem(item)
            result = QImage(pix.size(), QImage.Format_ARGB32_Premultiplied)
            result.fill(Qt.transparent)
            painter = QPainter(result)
            scene.render(painter)
            painter.end()
            return QPixmap.fromImage(result)
        except Exception:
            return pix

    def _update_card_backdrop_blur(self):
        """Update blurred underlay inside the glass `card` based on current background."""
        try:
            bg_pix = self._bg_label.pixmap()
            if bg_pix is None or bg_pix.isNull():
                return
            g = self.card.geometry()  # In dialog coordinates
            # Copy the region under the card from the dialog-sized background pixmap
            source = bg_pix.copy(g)
            blurred = self._apply_blur(source, radius=18)

            # Place the underlay exactly behind the card's content area
            self._card_bg.setGeometry(0, 0, self.card.width(), self.card.height())
            self._card_bg.setPixmap(blurred)

            # Build a notch-aware rounded mask for the underlay
            path = QPainterPath()
            radius = getattr(self.card, '_radius', 32)
            path.addRoundedRect(0, 0, self.card.width(), self.card.height(), radius, radius)
            if getattr(self.card, '_notch', False):
                notch_w = getattr(self.card, '_notch_w', 220)
                notch_h = getattr(self.card, '_notch_h', 140)
                notch_y = getattr(self.card, '_notch_y', 10)
                notch_r = getattr(self.card, '_notch_radius', 18)
                notch_x = (self.card.width() - notch_w) / 2
                notch = QPainterPath()
                notch.addRoundedRect(notch_x, notch_y, notch_w, notch_h, notch_r, notch_r)
                path = path.subtracted(notch)

            region = QRegion(path.toFillPolygon().toPolygon())
            self._card_bg.setMask(region)
            self._card_bg.lower()
        except Exception:
            pass

    def resizeEvent(self, event):
        # Unified resize handling: set bg/overlay geometry and refresh blur
        try:
            super().resizeEvent(event)
        except Exception:
            pass
        try:
            # Stretch background and overlay to full window size
            self._bg_label.setGeometry(0, 0, self.width(), self.height())
            self._overlay.setGeometry(0, 0, self.width(), self.height())
            # Ensure overlay sits above background
            self._bg_label.stackUnder(self._overlay)
        except Exception:
            pass
        # Refresh background and blurred underlay when dialog resizes
        self._update_background_pixmap()
        self._update_card_backdrop_blur()
        # Keep Hyundai logo centered in the notch
        self._position_logo_in_notch()
        # Keep the title wrapper the same width as the card so it aligns horizontally
        try:
            if hasattr(self, 'title_wrap'):
                self.title_wrap.setFixedWidth(self.card.width())
        except Exception:
            pass

    def _position_logo_in_notch(self):
        """Center the Hyundai logo label inside the GlassCard notch."""
        try:
            if not hasattr(self, 'hyundai_logo') or self.hyundai_logo.parent() is not self.card:
                return
            # Use the notch geometry from the GlassCard
            notch_y = getattr(self.card, '_notch_y', 10)
            notch_h = getattr(self.card, '_notch_h', 120)
            logo_w = self.hyundai_logo.width()
            logo_h = self.hyundai_logo.height()
            x = int((self.card.width() - logo_w) / 2)
            y = int(notch_y + (notch_h - logo_h) / 2)
            self.hyundai_logo.move(max(0, x), max(0, y))
            self.hyundai_logo.raise_()
        except Exception:
            pass

    def try_login(self):
        self.login_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText("")

        # Use QTimer to avoid freezing the GUI during DB operation
        QTimer.singleShot(100, self._do_login)

    def _do_login(self):
        username = self.username_entry.text().strip()
        password = self.password_entry.text().strip()

        if not username or not password:
            self.status_label.setText("Username and password are required.")
            self._reset_ui()
            return

        # Hash the entered password to compare with stored encrypted password
        hashed_password = hashlib.sha256(password.encode()).hexdigest()

        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    c.execute('SELECT user_id, username, role, finger_id FROM users WHERE username=? AND password=?', (username, hashed_password))
                    user = c.fetchone()
            
            if user:
                self.user_info = {'user_id': user[0], 'username': user[1], 'role': user[2], 'finger_id': user[3]}
                self.accept() # Close the dialog and return QDialog.Accepted
            else:
                self.status_label.setText("Invalid credentials.")
        except pyodbc.Error as e:
            self.status_label.setText("DB connection error.")
            # Show SQL configuration dialog
            reply = QMessageBox.question(
                self, "Database Connection Failed", 
                f"Could not connect to the database.\nError: {e}\n\nWould you like to configure SQL Server settings?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                # Show SQL configuration dialog
                sql_dialog = SQLConfigDialog(self)
                if sql_dialog.exec_() == QDialog.Accepted:
                    # Reload settings and retry login
                    try:
                        self.db_settings = get_database_settings()
                        # Retry the login with new settings
                        self._do_login()
                        return
                    except Exception as retry_error:
                        self.status_label.setText("Failed to reload settings after configuration.")
                        QMessageBox.critical(self, "Error", f"Failed to reload settings: {retry_error}")
                else:
                    self.status_label.setText("SQL configuration cancelled.")
            else:
                self.status_label.setText("Database connection failed.")
        except Exception as e:
            self.status_label.setText("An unexpected error occurred.")
            QMessageBox.critical(self, "Error", f"An unexpected error occurred.\nError: {e}")
        finally:
            self._reset_ui()

    def _reset_ui(self):
        self.progress_bar.setVisible(False)
        self.login_btn.setEnabled(True)
        self.cancel_btn.setEnabled(True)
        self.fingerprint_btn.setEnabled(True)

    def get_user_info(self):
        return self.user_info

    def try_fingerprint_login(self):
        """Login using fingerprint from SAVIOR DB TEMPDATA table"""
        self.status_label.setText("Waiting for fingerprint scan...")
        self.progress_bar.setVisible(True)
        self.fingerprint_btn.setEnabled(False)
        
        QTimer.singleShot(100, self._do_fingerprint_login) 

    # def _do_fingerprint_login(self):
    #     """Check SAVIOR DB TEMPDATA for recent fingerprint and authenticate"""

    #     if start_time is None:
    #         start_time = time.time()

    #     try:
    #         # Connect to SAVIOR database to get paycode list
    #         savior_settings = self.db_settings.get('savior_database', {})
    #         savior_conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-2Y26DHA')};DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_1234')}"
                
    #         with pyodbc.connect(savior_conn_str) as savior_conn:
    #             with savior_conn.cursor() as c:
    #                 # Get latest CARD_NO from TEMPDATA
    #                 c.execute("SELECT TOP 1 CARDNO FROM TEMPDATA1  WHERE DATEDIFF(SECOND ,[OFFICEPUNCH],GETDATE()) < 1 ORDER BY OFFICEPUNCH DESC")
    #                 row = c.fetchone()
                    
    #                 if not row or not row[0]:
    #                     self.status_label.setText("No fingerprint detected. Please scan finger.")
    #                     self._reset_ui()
    #                     return
                    
    #                 card_no = str(row[0]).strip()
    #                 paycode1 = card_no
    #                 paycode2 = card_no
    #                 # # Extract paycode parts (concatenated data)
    #                 # if len(card_no) >= 4:
    #                 #     paycode1 = card_no[:2]  # First 2 chars
    #                 #     paycode2 = card_no[2:4]  # Next 2 chars
    #                 # else:
    #                 #     paycode1 = card_no
    #                 #     paycode2 = ""
    #                 # Extract paycode parts (concatenated data)
                               
    #         # Check against MESDB3 users table
    #         MESDB3_conn_str = (
    #             f"DRIVER={{ODBC Driver 17 for SQL Server}};"
    #             f"SERVER={self.db_settings['server']};"
    #             f"DATABASE={self.db_settings['name']};"
    #             f"UID={self.db_settings['username']};"
    #             f"PWD={self.db_settings['password']}"
    #         )
            
    #         with pyodbc.connect(MESDB3_conn_str) as MESDB3_conn:
    #             with MESDB3_conn.cursor() as c:
    #                 # Check if any user has matching finger_id (paycode1 or paycode2)
    #                 c.execute("""
    #                     SELECT user_id, username, role, finger_id 
    #                     FROM users 
    #                     WHERE finger_id = ? OR finger_id = ?
    #                 """, (paycode1, paycode2))
                    
    #                 user = c.fetchone()
                
    #                 if user:
    #                     self.user_info = {
    #                         'user_id': user[0], 
    #                         'username': user[1], 
    #                         'role': user[2], 
    #                         'finger_id': user[3]
    #                     }
    #                     self.status_label.setText(f"Fingerprint login successful: {user[1]}")
    #                     QTimer.singleShot(1000, self.accept)
    #                 else:
    #                     self.status_label.setText("Fingerprint not registered. Please register first.")
    #                     self._reset_ui()
                        
    #     except Exception as e:
    #         # Show informative dialog about SAVIOR database unavailability
    #         print(f"[WARNING] Fingerprint login failed - SAVIOR database issue: {e}")
            
    #         # Show user-friendly message
    #         QMessageBox.warning(
    #             self, 
    #             "SAVIOR Database Unavailable", 
    #             "SAVIOR database is not available for fingerprint authentication.\n\n"
    #             "Possible reasons:\n"
    #             "• SAVIOR database server is not running\n"
    #             "• Database connection settings are incorrect\n"
    #             "• TEMPDATA table does not exist\n\n"
    #             "Please use username/password login or contact administrator to configure SAVIOR database."
    #         )
            
    #         self.status_label.setText("Fingerprint login unavailable - use username/password")
    #         self._reset_ui()
    def _do_fingerprint_login(self, start_time=None, retry_count=0):
        """Check SAVIOR DB TEMPDATA for recent fingerprint and authenticate
        
        Args:
            start_time: Timestamp when fingerprint scanning started
            retry_count: Number of retry attempts made
        """
        import time
        if start_time is None:
            start_time = time.time()
            self.status_label.setText("Please scan your fingerprint...")
            self.progress_bar.setRange(0, 50)  # 5 seconds * 10 retries = 50 total steps
            self.progress_bar.setValue(0)
        try:
            # Connect to SAVIOR database to get paycode list
            savior_settings = self.db_settings.get('savior_database', {})
            savior_conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-2Y26DHA')};DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_1234')}"
                
            with pyodbc.connect(savior_conn_str) as savior_conn:
                with savior_conn.cursor() as c:
                    # Get the most recent CARDNO from TEMPDATA with officepunch within last second
                    c.execute("""
                        SELECT TOP 1 CARDNO 
                        FROM TEMPDATA1 
                        WHERE DATEDIFF(SECOND, [officepunch], GETDATE()) < 1 
                        ORDER BY officepunch DESC
                    """)
                    row = c.fetchone()
                    
                    if row and row[0]:
                        card_no = str(row[0]).strip()
                        count = 1
                    else:
                        count = 0
                    
                    if count == 0:
                        # Check if we've exceeded the 5-second timeout
                        elapsed = time.time() - start_time
                        if elapsed >= 10.0:  # 5 seconds timeout
                            self.status_label.setText("Fingerprint scan timed out. Please try again.")
                            self._reset_ui()
                            return
                            
                        # Update progress bar
                        progress = int((elapsed / 5.0) * 50)  # Scale to 50 steps
                        self.progress_bar.setValue(min(progress, 50))
                        
                        # Schedule next retry with updated parameters
                        QTimer.singleShot(100, lambda: self._do_fingerprint_login(start_time, retry_count + 1))
                        return
                    
                    # Get the most recent CARD_NO from TEMPDATA with timestamp
                    # c.execute("""
                    #     SELECT TOP 1 CARDNO 
                    #     FROM TEMPDATA1 
                    #     WHERE DATEDIFF(MILLISECOND, [OFFICEPUNCH], GETDATE()) < 1000
                    #     ORDER BY OFFICEPUNCH DESC
                    # """)

                    c.execute("""
                        SELECT TOP 1 CARDNO 
                        FROM TEMPDATA1  WHERE DATEDIFF(SECOND ,[OFFICEPUNCH],GETDATE()) < 1
                        ORDER BY OFFICEPUNCH DESC
                    """)
                    
                    row = c.fetchone()
                    
                    if not row or not row[0]:
                        self.status_label.setText("No recent fingerprint scan detected. Please try again.")
                        self._reset_ui()
                        return
                    
                    # Clear the TEMPDATA after successful read to prevent re-use
                    # c.execute("DELETE FROM TEMPDATA")
                    # savior_conn.commit()
                    
                    card_no = str(row[0]).strip()
                    paycode1 = card_no
                    paycode2 = card_no
                    
                    # Extract paycode parts (concatenated data)
                    # if len(card_no) >= 4:
                    #     paycode1 = card_no[:2]  # First 2 chars
                    #     paycode2 = card_no[2:4]  # Next 2 chars
                    # else:
                    #     paycode1 = card_no
                    #     paycode2 = ""
            
            # Check against MESDB3 users table
            MESDB3_conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(MESDB3_conn_str) as MESDB3_conn:
                with MESDB3_conn.cursor() as c:
                    # Check if any user has matching finger_id (paycode1 or paycode2)
                    c.execute("""
                        SELECT user_id, username, role, finger_id 
                        FROM users 
                        WHERE finger_id = ? OR finger_id = ?
                    """, (paycode1, paycode2))
                    
                    user = c.fetchone()
                
                    if user:
                        self.user_info = {
                            'user_id': user[0], 
                            'username': user[1], 
                            'role': user[2], 
                            'finger_id': user[3]
                        }
                        self.status_label.setText(f"Fingerprint login successful: {user[1]}")
                        QTimer.singleShot(1000, self.accept)
                    else:
                        self.status_label.setText("Fingerprint not registered. Please register first.")
                        self._reset_ui()
                        
        except Exception as e:
            # Show informative dialog about SAVIOR database unavailability
            print(f"[WARNING] Fingerprint login failed - SAVIOR database issue: {e}")
            
            # Show user-friendly message
            QMessageBox.warning(
                self, 
                "SAVIOR Database Unavailable", 
                "SAVIOR database is not available for fingerprint authentication.\n\n"
                "Possible reasons:\n"
                "• SAVIOR database server is not running\n"
                "• Database connection settings are incorrect\n"
                "• TEMPDATA table does not exist\n\n"
                "Please use username/password login or contact administrator to configure SAVIOR database."
            )
            
            self.status_label.setText("Fingerprint login unavailable - use username/password")
            self._reset_ui()

    def show_registration_dialog(self):
        """Show user registration dialog (admin/engineer only)"""
        # First check if current user is admin/engineer
        if not self._check_admin_access():
            return
            
        dialog = UserRegistrationDialog(self.db_settings, self)
        if dialog.exec_() == QDialog.Accepted:
            self.status_label.setText("User registered successfully!")

    def _check_admin_access(self):
        """Check if current session has admin/engineer access"""
        # Use a scoped, styled dialog to avoid white-on-white buttons and width issues
        dlg = AdminAccessDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return False
        username = dlg.username()
        password = dlg.password()
        
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    # Hash the entered password to compare with stored encrypted password
                    hashed_password = hashlib.sha256(password.encode()).hexdigest()
                    c.execute('SELECT role FROM users WHERE username=? AND password=?', (username, hashed_password))
                    user = c.fetchone()
                    
                    if user and user[0] in ['admin', 'engineer']:
                        return True
                    else:
                        QMessageBox.warning(self, 'Access Denied', 'Only Admin/Engineer can register users.')
                        return False
                        
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Authentication failed: {e}')
            return False

class UserRegistrationDialog(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.setWindowTitle("User Registration")
        self.setObjectName("UserRegistrationDialog")
        self.setFixedSize(420, 340)
        self.init_ui()
        self.apply_styles()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        form_layout = QFormLayout()
        
        self.username_entry = QLineEdit()
        self.username_entry.setPlaceholderText("Enter username")
        
        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        self.password_entry.setPlaceholderText("Enter password")
        
        self.role_combo = QComboBox()
        self.role_combo.addItems(["operator", "engineer", "admin"])
        
        self.paycode_combo = QComboBox()
        self.paycode_combo.setEditable(True)
        self.load_paycodes()
        
        form_layout.addRow(QLabel("Username:"), self.username_entry)
        form_layout.addRow(QLabel("Password:"), self.password_entry)
        form_layout.addRow(QLabel("Role:"), self.role_combo)
        form_layout.addRow(QLabel("Paycode (Fingerprint ID):"), self.paycode_combo)
        
        layout.addLayout(form_layout)
        
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("color: red;")
        layout.addWidget(self.status_label)
        
        button_layout = QHBoxLayout()
        self.register_btn = QPushButton("Register")
        self.register_btn.setObjectName("Success")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("Ghost")
        
        button_layout.addStretch()
        button_layout.addWidget(self.register_btn)
        button_layout.addWidget(self.cancel_btn)
        layout.addLayout(button_layout)
        
        self.register_btn.clicked.connect(self.register_user)
        self.cancel_btn.clicked.connect(self.reject)

    def apply_styles(self):
        # Scoped stylesheet for the registration dialog only
        self.setStyleSheet(
            """
            QDialog#UserRegistrationDialog { background: palette(window); }
            QDialog#UserRegistrationDialog QLabel { color: #1f2937; }
            QDialog#UserRegistrationDialog QLineEdit, QDialog#UserRegistrationDialog QComboBox {
                background: rgba(255,255,255,0.95); color: #0f172a; border: 1px solid rgba(15,23,42,0.15); border-radius: 10px; padding: 6px 8px;
            }
            QDialog#UserRegistrationDialog QPushButton { color: #ffffff; border-radius: 18px; padding: 8px 14px; }
            QDialog#UserRegistrationDialog QPushButton#Success { background-color: #10b981; border: 1px solid #059669; }
            QDialog#UserRegistrationDialog QPushButton#Success:hover { background-color: #0fb07a; }
            QDialog#UserRegistrationDialog QPushButton#Success:pressed { background-color: #0a8e63; }
            QDialog#UserRegistrationDialog QPushButton#Ghost { background-color: transparent; border: 1px solid rgba(0,0,0,0.25); color: #111827; }
            QDialog#UserRegistrationDialog QPushButton#Ghost:hover { background-color: rgba(0,0,0,0.05); }
            QDialog#UserRegistrationDialog QPushButton#Ghost:pressed { background-color: rgba(0,0,0,0.10); }
            """
        )

    def load_paycodes(self):
        """Load paycodes from SAVIOR DB MASTER_DATA table"""
        try:
            savior_settings = self.db_settings.get('savior_database', {})
            savior_conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-2Y26DHA')};"
                f"DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_1234')}"
            )
            with pyodbc.connect(savior_conn_str) as conn:
                with conn.cursor() as c:
                    c.execute("SELECT DISTINCT paycode, username FROM [rms_afis_MasterDB] ORDER BY paycode")
                    rows = c.fetchall()
                    for row in rows:
                        if row[0]:
                            # self.paycode_combo.addItem(str(row[0]))
                            display_text_fin =f"{row[0]}-{row[1]}" if row[1] else str(str(row[0]))
                            self.paycode_combo.addItem(display_text_fin,userData=row[0])

        except Exception as e:
            # Informative message + sensible defaults
            print(f"[WARNING] Failed to load paycodes from SAVIOR database: {e}")
            QMessageBox.information(
                self,
                "SAVIOR Database Unavailable",
                "SAVIOR database is not available for loading fingerprint paycodes.\n\n"
                "You can still register users by:\n"
                "• Using default paycode options (01-10)\n"
                "• Entering custom fingerprint IDs manually\n\n"
                "Note: SAVIOR database integration will be available when the database is configured."
            )
            default_paycodes = ["415", "503", "03", "04", "05", "06", "07", "08", "09", "10"]
            for paycode in default_paycodes:
                self.paycode_combo.addItem(paycode)
            self.paycode_combo.setEditable(True)

    def register_user(self):
        """Register new user in MESDB3 users table"""
        username = self.username_entry.text().strip()
        password = self.password_entry.text().strip()
        role = self.role_combo.currentText()

        selected_text = self.paycode_combo.currentText()
        paycode_fin = selected_text.split('-')[0].strip()
        finger_id = paycode_fin
        
        if not username or not password or not finger_id:
            self.status_label.setText("All fields are required.")
            return
            
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    # Check if username already exists
                    c.execute("SELECT COUNT(*) FROM users WHERE username = ?", (username,))
                    if c.fetchone()[0] > 0:
                        self.status_label.setText("Username already exists.")
                        return
                    # Check if finger_id already exists
                    c.execute("SELECT COUNT(*) FROM users WHERE finger_id = ?", (finger_id,))
                    if c.fetchone()[0] > 0:
                        self.status_label.setText("Fingerprint ID already registered.")
                        return
                    
                    # Insert new user with hashed password
                    hashed_password = hashlib.sha256(password.encode()).hexdigest()
                    c.execute(
                        """
                        INSERT INTO users (username, password, role, finger_id) 
                        VALUES (?, ?, ?, ?)
                        """,
                        (username, hashed_password, role, finger_id)
                    )
                    
                    conn.commit()
                    self.accept()
                    
        except pyodbc.Error as e:
            # Handle unique constraint violation codes (SQL Server: 2627, 2601)
            err = str(e)
            if '2627' in err or '2601' in err:
                self.status_label.setText("Duplicate detected. Username or Fingerprint already exists.")
            else:
                self.status_label.setText(f"Registration failed: {e}")
        except Exception as e:
            self.status_label.setText(f"Registration failed: {e}")

class AdminAccessDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AdminAccessDialog")
        self.setWindowTitle("Admin Access Required")
        self.setFixedSize(380, 320)
        self._init_ui()
        self._apply_styles()

    def _init_ui(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(10)

        title = QLabel("Admin access required")
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignCenter)
        v.addWidget(title)

        form = QFormLayout()
        self._user = QLineEdit()
        self._user.setPlaceholderText("Enter admin username")
        self._pass = QLineEdit()
        self._pass.setPlaceholderText("Enter admin password")
        self._pass.setEchoMode(QLineEdit.Password)
        form.addRow(QLabel("Username:"), self._user)
        form.addRow(QLabel("Password:"), self._pass)
        v.addLayout(form)

        self.status = QLabel("")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setObjectName("Status")
        v.addWidget(self.status)

        row = QHBoxLayout()
        row.addStretch()
        self.ok_btn = QPushButton("Continue")
        self.ok_btn.setObjectName("Primary")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("Ghost")
        row.addWidget(self.ok_btn)
        row.addWidget(self.cancel_btn)
        v.addLayout(row)

        self.ok_btn.clicked.connect(self._on_ok)
        self.cancel_btn.clicked.connect(self.reject)

    def _apply_styles(self):
        self.setStyleSheet(
            """
            QDialog#AdminAccessDialog { background: palette(window); }
            QDialog#AdminAccessDialog QLabel { color: #1f2937; }
            QDialog#AdminAccessDialog QLabel#Title { color: #0f172a; font-weight: 700; font-size: 16px; }
            QDialog#AdminAccessDialog QLabel#Status { color: #b91c1c; font-size: 12px; }
            QDialog#AdminAccessDialog QLineEdit {
                background: #ffffff; color: #0f172a; border: 1px solid rgba(15,23,42,0.15); border-radius: 10px; padding: 8px 10px;
            }
            QDialog#AdminAccessDialog QPushButton { color: #ffffff; border-radius: 18px; padding: 8px 14px; border: 1px solid rgba(0,0,0,0.10); }
            QDialog#AdminAccessDialog QPushButton#Primary { background: #0f766e; border: 1px solid #0d9488; }
            QDialog#AdminAccessDialog QPushButton#Primary:hover { background: #0d8b82; }
            QDialog#AdminAccessDialog QPushButton#Primary:pressed { background: #0b6b63; }
            QDialog#AdminAccessDialog QPushButton#Ghost { background: transparent; color: #111827; }
            QDialog#AdminAccessDialog QPushButton#Ghost:hover { background: rgba(0,0,0,0.05); }
            QDialog#AdminAccessDialog QPushButton#Ghost:pressed { background: rgba(0,0,0,0.10); }
            """
        )

    def _on_ok(self):
        if not self._user.text().strip() or not self._pass.text().strip():
            self.status.setText("Username and password are required.")
            return
        self.accept()

    def username(self) -> str:
        return self._user.text().strip()

    def password(self) -> str:
        return self._pass.text().strip()

class UserManagementDialog(QDialog):
    def __init__(self, db_settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("User Management")
        self.resize(600, 400)
        self.db_settings = db_settings
        self.users = self._load_users_from_db() if db_settings else {}
        self.init_ui()
        self.load_users()

    def _load_users_from_db(self):
        """Load users from SQL database instead of JSON file"""
        users = {}
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT username, role, finger_id FROM users")
                for row in cursor.fetchall():
                    users[row[0]] = {
                        'role': row[1],
                        'finger_id': row[2] if row[2] else ''
                    }
        except Exception as e:
            print(f"[ERROR] Failed to load users from database: {e}")
        return users

    def _save_users_to_db(self):
        """Save users to SQL database instead of JSON file"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                # Update or insert users
                for username, info in self.users.items():
                    cursor.execute("""
                        IF EXISTS (SELECT 1 FROM users WHERE username = ?)
                            UPDATE users SET role = ?, last_login = ? WHERE username = ?
                        ELSE
                            INSERT INTO users (username, role, last_login) VALUES (?, ?, ?)
                    """, (username, info['role'], info.get('last_login'), username, username, info['role'], info.get('last_login')))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save users to database: {e}")

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Username", "Role", "Fingerprint ID"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(QLabel("Manage users below. Select a row to edit or delete."))
        layout.addWidget(self.table)
        btn_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add User")
        self.add_btn.clicked.connect(self.add_user)
        btn_layout.addWidget(self.add_btn)
        self.edit_btn = QPushButton("Edit Selected")
        self.edit_btn.clicked.connect(self.edit_selected)
        btn_layout.addWidget(self.edit_btn)
        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.clicked.connect(self.delete_selected)
        btn_layout.addWidget(self.delete_btn)
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.save_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)
        layout.addLayout(btn_layout)

    def load_users(self):
        self.table.setRowCount(0)
        for username, info in self.users.items():
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(username))
            self.table.setItem(row, 1, QTableWidgetItem(info.get('role', 'user')))
            self.table.setItem(row, 2, QTableWidgetItem(str(info.get('finger_id', ''))))

    def add_user(self):
        username, ok = QInputDialog.getText(self, "Add User", "Username:")
        if not ok or not username:
            return
        if username in self.users:
            QMessageBox.warning(self, "Exists", "User already exists.")
            return
        password, ok = QInputDialog.getText(self, "Add User", "Password:", QLineEdit.Password)
        if not ok or not password:
            return
        role, ok = QInputDialog.getItem(self, "Add User", "Role:", ["admin", "engineer", "operator"], 1, False)
        if not ok:
            return
        # Prompt for required fingerprint ID (avoid NULL unique constraint issues)
        while True:
            finger_id, ok = QInputDialog.getText(self, "Add User", "Fingerprint ID (required):")
            if not ok:
                return
            finger_id = (finger_id or '').strip()
            if finger_id:
                break
            QMessageBox.warning(self, "Missing Fingerprint ID", "Please enter a Fingerprint ID.")
        # Check uniqueness in DB before saving
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM users WHERE finger_id = ?", (finger_id,))
                if cursor.fetchone()[0] > 0:
                    QMessageBox.warning(self, "Exists", "Fingerprint ID already registered. Use a different one.")
                    return
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to validate fingerprint uniqueness: {e}")
            return
        self.users[username] = {
            'password': self._hash_password(password),
            'role': role,
            'finger_id': finger_id
        }
        self._save_user_to_db(username, password, role, finger_id)
        self.load_users()

    def edit_selected(self):
        selected = self.table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "No Selection", "Select a user to edit.")
            return
        row = selected[0].row()
        username = self.table.item(row, 0).text()
        info = self.users.get(username, {})
        new_password, ok = QInputDialog.getText(self, "Edit User", f"New Password for {username} (leave blank to keep current):", QLineEdit.Password)
        if ok and new_password:
            info['password'] = self._hash_password(new_password)
        new_role, ok = QInputDialog.getItem(self, "Edit User", f"Role for {username}:", ["admin", "engineer", "operator"], 0 if info.get('role') == 'admin' else (1 if info.get('role') == 'engineer' else 2), False)
        if ok:
            info['role'] = new_role
        self.users[username] = info
        if 'password' in info:
            self._update_user_in_db(username, info)
        else:
            self._update_user_role_in_db(username, info['role'])
        self.load_users()

    def delete_selected(self):
        selected = self.table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "No Selection", "Select a user to delete.")
            return
        row = selected[0].row()
        username = self.table.item(row, 0).text()
        if QMessageBox.question(self, "Delete User", f"Delete user '{username}'?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self._delete_user_from_db(username)
            self.users.pop(username, None)
            self.load_users()

    def _save_user_to_db(self, username, password, role, finger_id):
        """Save new user to SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO users (username, password, role, finger_id) VALUES (?, ?, ?, ?)", 
                               (username, self._hash_password(password), role, finger_id.strip()))
                conn.commit()
        except pyodbc.Error as e:
            err = str(e)
            if '2627' in err or '2601' in err:
                QMessageBox.critical(self, "Error", "Duplicate detected. Username or Fingerprint already exists.")
            else:
                QMessageBox.critical(self, "Error", f"Failed to save user to database: {e}")

    def _update_user_in_db(self, username, info):
        """Update user in SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE users SET password = ?, role = ? WHERE username = ?", 
                             (info['password'], info['role'], username))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update user in database: {e}")

    def _update_user_role_in_db(self, username, role):
        """Update user role in SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update user role in database: {e}")

    def _delete_user_from_db(self, username):
        """Delete user from SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM users WHERE username = ?", (username,))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete user from database: {e}")

    def _hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

class FingerprintLoginDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.user_info = None
        self.setWindowTitle("Login Required")
        self.setFixedSize(340, 260)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Scan your finger to login"))
        scan_btn = QPushButton("Scan Finger")
        scan_btn.clicked.connect(self.scan_finger)
        layout.addWidget(scan_btn)
        self.status = QLabel("Waiting for scan or admin login...")
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Or login as admin:"))
        form = QFormLayout()
        self.admin_user_entry = QLineEdit()
        self.admin_pw_entry = QLineEdit()
        self.admin_pw_entry.setEchoMode(QLineEdit.Password)
        form.addRow("Admin Username:", self.admin_user_entry)
        form.addRow("Admin Password:", self.admin_pw_entry)
        layout.addLayout(form)
        admin_btn = QPushButton("Admin Login")
        admin_btn.clicked.connect(self.admin_login)
        layout.addWidget(admin_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        layout.addWidget(self.cancel_btn)

    def scan_finger(self):
        self.finger_id = f"FINGER_{random.randint(10000,99999)}"
        self.status.setText(f"Scanned Finger ID: {self.finger_id}. Checking...")
        QTimer.singleShot(500, self.check_finger)

    def check_finger(self):
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute("SELECT user_id, username, role FROM users WHERE finger_id=?", (self.finger_id,))
            row = c.fetchone()
            conn.close()
            if row:
                self.user_info = {'user_id': row[0], 'username': row[1], 'role': row[2], 'finger_id': self.finger_id}
                self.accept()
            else:
                self.status.setText("Finger not recognized. Try again or use admin login.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def admin_login(self):
        username = self.admin_user_entry.text().strip()
        password = self.admin_pw_entry.text().strip()
        if not username or not password:
            self.status.setText("Enter admin username and password.")
            return
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            # Hash the entered password to compare with stored encrypted password
            hashed_password = hashlib.sha256(password.encode()).hexdigest()
            c.execute("SELECT user_id, username, role, finger_id FROM users WHERE username=? AND password=? AND role='admin'", (username, hashed_password))
            row = c.fetchone()
            conn.close()
            if row:
                self.user_info = {'user_id': row[0], 'username': row[1], 'role': row[2], 'finger_id': row[3]}
                self.accept()
            else:
                self.status.setText("Admin login failed. Check credentials.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def get_user_info(self):
        return self.user_info

class FingerprintRegistrationDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.setWindowTitle("Register Fingerprint")
        self.setFixedSize(340, 220)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Register a new fingerprint for a user"))
        form = QFormLayout()
        self.username_entry = QLineEdit()
        form.addRow("Username:", self.username_entry)
        self.finger_id_entry = QLineEdit()
        form.addRow("Finger ID:", self.finger_id_entry)
        layout.addLayout(form)
        scan_btn = QPushButton("Scan Finger (Simulate)")
        scan_btn.clicked.connect(self.scan_finger)
        layout.addWidget(scan_btn)
        self.status = QLabel("")
        layout.addWidget(self.status)
        save_btn = QPushButton("Register")
        save_btn.clicked.connect(self.register_fingerprint)
        layout.addWidget(save_btn)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        layout.addWidget(cancel_btn)

    def scan_finger(self):
        import random
        finger_id = f"FINGER_{random.randint(10000,99999)}"
        self.finger_id_entry.setText(finger_id)
        self.status.setText(f"Scanned Finger ID: {finger_id}")

    def register_fingerprint(self):
        username = self.username_entry.text().strip()
        finger_id = self.finger_id_entry.text().strip()
        if not username or not finger_id:
            self.status.setText("Username and Finger ID required.")
            return
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute("UPDATE users SET finger_id=? WHERE username=?", (finger_id, username))
            conn.commit()
            conn.close()
            self.status.setText(f"Fingerprint registered for {username}.")
            QTimer.singleShot(1000, self.accept)
        except Exception as e:
            self.status.setText(f"DB error: {e}")

# Example usage:
if __name__ == '__main__':
    # This is for testing the dialog independently
    # In the main app, you'll import and use LoginDialogQt directly
    app = QApplication(sys.argv)
    
    # IMPORTANT: Replace with your actual DB settings for testing
    test_db_settings = {
        'server': 'your_server_name',
        'name': 'your_database_name',
        'username': 'your_db_username',
        'password': 'your_db_password'
    }

    dialog = LoginDialogQt(test_db_settings)
    if dialog.exec_() == QDialog.Accepted:
        user = dialog.get_user_info()
        print("Login successful!")
        print(f"User Info: {user}")
    else:
        print("Login cancelled.")
    
    sys.exit()
