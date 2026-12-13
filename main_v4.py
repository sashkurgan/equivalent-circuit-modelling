import sys
import os
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QGraphicsView, QGraphicsScene,
    QGraphicsItem, QMenu, QWidget, QVBoxLayout, QHBoxLayout,
    QInputDialog, QDialog, QFormLayout, QLineEdit, QDialogButtonBox,
    QLabel, QTabWidget, QPushButton, QGraphicsSceneMouseEvent, QMessageBox, QDialog, QTextEdit
)

from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QCursor  # Убрали QSvgRenderer отсюда
from PySide6.QtSvg import QSvgRenderer  # <- Добавили правильный импорт
from PySide6.QtCore import Qt, QPointF, QRectF
import numpy as np

# --- 1. Класс для представления Элемента Схемы (БАЗОВЫЙ КЛАСС) ---

class SchemeElement(QGraphicsItem):
    def __init__(self, name="Элемент", parent=None):
        super().__init__(parent)
        self.name = name
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(1)  # Всегда поверх линий
        self.connections = set()

        self.size = 50
        # Базовый квадрат для иконки
        self.rect = QRectF(-self.size / 2, -self.size / 2, self.size, self.size)
        self.color = QColor(150, 150, 150)
        self.svg_path = ""

    def get_display_params(self):
        """Возвращает список строк для отображения параметров."""
        return []

    def get_edit_fields(self):
        """Специфические поля ввода для диалога."""
        return {}

    def apply_edited_data(self, data):
        """Применяет базовое имя."""
        if data.get('name'):
            self.name = data['name']

    def boundingRect(self):
        """Определяет расширенные границы элемента с гарантированным запасом,
                чтобы избежать шлейфов и артефактов при перемещении"""

        # Текст имени сверху занимает
        start_y = -self.size / 2 - 30

        # Высота, которую занимает сама иконка + область имени сверху
        total_height = self.size + 30

        #  параметры снизу
        extra_height = 15  # Начальный отступ под параметры (current_y = bottom + 15)
        params = self.get_display_params()
        if params:
            extra_height += len(params) * 18  # Шаг строки параметров в paint() равен 18

        total_height += extra_height + 20  # Дополнительный технический запас снизу

        # Возвращаем честную коробку:
        # Ширина 200 (от -100 до 100), Y стартует сильно выше иконки, высота покрывает всё
        return QRectF(-100, start_y, 200, total_height)

    def paint(self, painter, option, widget):
        # 1. Отрисовка графической части (иконка или маркер)
        renderer = None
        if self.svg_path and os.path.exists(self.svg_path):
            renderer = QSvgRenderer(self.svg_path)

        if renderer and renderer.isValid():
            renderer.render(painter, self.rect)

            # Аккуратный синий пунктир выделения СТРОГО по контуру иконки
            if self.isSelected():
                painter.setPen(QPen(QColor(0, 120, 215), 1, Qt.DashLine))
                painter.drawRect(self.rect)
        else:
            # Заглушка, если SVG нет: рисуем просто аккуратный скругленный бокс без жирной обводки
            painter.setBrush(self.color)
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(self.rect, 5, 5)
            if self.isSelected():
                painter.setPen(QPen(Qt.black, 1, Qt.DashLine))
                painter.drawRoundedRect(self.rect, 5, 5)

        # 2. Отрисовка текстового блока (Имя + Параметры)
        painter.setPen(Qt.black)

        # Точка старта текста — сразу под иконкой (+15px отступа)
        current_y = self.rect.bottom() + 15

        # Пишем имя элемента (жирным для читаемости)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        # Ограничиваем область рисования строго в рамках -100 до 100
        painter.drawText(QRectF(-100, self.rect.top() - 25, 200, 20), Qt.AlignCenter, self.name)

        # Пишем параметры (обычным шрифтом)
        font.setBold(False)
        painter.setFont(font)

        params = self.get_display_params()
        for param in params:
            current_y += 18  # Комфортный шаг для шрифта, исключающий наложение
            painter.drawText(QRectF(-self.size / 2, current_y-40, 200, 20), Qt.AlignLeft, param)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            for connection in self.connections:
                connection.updatePosition()
        return super().itemChange(change, value)

    def add_connection(self, connection):
        self.connections.add(connection)

    def remove_connection(self, connection):
        if connection in self.connections:
            self.connections.remove(connection)

    def contextMenuEvent(self, event):
        menu = QMenu()
        action_edit_name = menu.addAction("Редактировать имя")
        menu.addSeparator()
        connect_menu = menu.addMenu(f"Начать соединение от {self.name}")
        action_cable = connect_menu.addAction("Кабельной линией (КЛ)")
        action_overhead = connect_menu.addAction("Воздушной линией (ВЛ)")
        delete_action = menu.addAction("Удалить элемент")
        action = menu.exec(event.screenPos())
        if action == action_edit_name:
            self.edit_name()
        elif action == action_cable:
            scene = self.scene()
            if isinstance(scene, SchemeScene):
                scene.start_connection_mode(self, CableLine)
        elif action == action_overhead:
            scene = self.scene()
            if isinstance(scene, SchemeScene):
                scene.start_connection_mode(self, OverheadLine)
        elif action == delete_action:
            self.remove_self()

    def remove_self(self):
        """Безопасное удаление элемента со сцены и очистка связей."""
        scene = self.scene()
        if scene:
            # 1. Сначала удаляем все связанные с этим элементом линии (если они есть)
            # Примечание: связанные ветви-линии (LineBranch) удаляются вместе с узлом
            for connection in list(self.connections):
                if connection in scene.items():
                    scene.removeItem(connection)

            # 2. Удаляем сам элемент со сцены
            scene.removeItem(self)

            # 3. Обновляем сцену, чтобы не оставалось визуальных артефактов
            scene.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            dialog = GenericEditDialog(self)
            if dialog.exec() == QDialog.Accepted:
                self.apply_edited_data(dialog.get_data())
                self.update()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def edit_name(self):
        new_name, ok = QInputDialog.getText(None, "Имя элемента", "Введите имя:", text=self.name)
        if ok and new_name.strip():
            self.name = new_name.strip()
            self.update()


# --- 1.1. Дочерний классы ---

#class ResistorElement(SchemeElement):
#    def __init__(self, name="R-Элемент", R=0.1, parent=None):
#        super().__init__(name, parent)
#        self.R = R
#        self.color = QColor(255, 180, 100)
#        self.svg_path = "изображения/resistor.svg"
#
#    def get_display_params(self):
#        return [f"R={self.R:.3f}"]
#
#    def get_edit_fields(self):
#        return {"Активное сопротивление R": self.R}
#
#    def apply_edited_data(self, data):
#        super().apply_edited_data(data)
#        try:
#            val = data.get("Активное сопротивление R")
#            if val is not None:
#                self.R = float(val)
#        except ValueError:
#            print("Ошибка ввода числа.")


class PowerSystemElement(SchemeElement):
    """Элемент: Источник питания (внешняя энергосистема).

    По главе 1 — «источник ЭДС»: моделируется как ЭДС за сопротивлением.
    Сопротивление источника определяется мощностью КЗ сети:
    Z_ист = U_ном²/S_кз, далее разложение на R и X через отношение X_E/R_E.
    Конечный генератор (S_ном, x″_d) — задел на этап расчёта КЗ (глава 3).
    """

    def __init__(self, name="Источник питания", U_nom=110.0, S_kz=1500000.0, x_e_r_e=10.0, parent=None):
        super().__init__(name, parent)
        self.U_nom = U_nom  # Номинальное напряжение, кВ
        self.S_kz = S_kz  # Мощность КЗ системы, кВА
        self.x_e_r_e = x_e_r_e  # Отношение X_E / R_E
        self.color = QColor(100, 200, 255)  # Нежно-голубой дефолтный цвет
        self.svg_path = "изображения/генератор.svg"

    def get_display_params(self):
        return [f"U={self.U_nom:.1f} кВ", f"Sкз={self.S_kz:.0f} кВА"]

    def get_edit_fields(self):
        return {
            "Номинальное напряжение U_ном (кВ)": self.U_nom,
            "Мощность КЗ системы S_кз (кВА)": self.S_kz,
            "Отношение X_E / R_E": self.x_e_r_e
        }

    def apply_edited_data(self, data):
        super().apply_edited_data(data)
        try:
            val_u = data.get("Номинальное напряжение U_ном (кВ)")
            val_s = data.get("Мощность КЗ системы S_кз (кВА)")
            val_x = data.get("Отношение X_E / R_E")

            if val_u is not None: self.U_nom = float(val_u)
            if val_s is not None: self.S_kz = float(val_s)
            if val_x is not None: self.x_e_r_e = float(val_x)
        except ValueError:
            print("Ошибка ввода параметров Системы.")


class TransformerElement(SchemeElement):
    """Элемент: Двухобмоточный трансформатор"""

    def __init__(self, name="Трансформатор", S_nom=6300.0, U_vn=35.0, U_nn=6.3,
                 u_k=7.5, P_k=46.5, P_xx=8.0, I_xx=0.9, parent=None):
        super().__init__(name, parent)
        self.S_nom = S_nom  # Номинальная мощность, кВА
        self.U_vn = U_vn  # Высшее напряжение, кВ
        self.U_nn = U_nn  # Низшее напряжение, кВ
        self.u_k = u_k  # Напряжение КЗ, % (опыт КЗ)
        self.P_k = P_k  # Потери КЗ, кВт (опыт КЗ)
        self.P_xx = P_xx  # Потери холостого хода, кВт (опыт ХХ)
        self.I_xx = I_xx  # Ток холостого хода, % (опыт ХХ)
        self.color = QColor(150, 100, 250)  # Фиолетовый дефолтный цвет
        self.svg_path = "изображения/двухобмоточный трансформатор.svg"

    def get_equivalent_circuit(self):
        """Параметры Г-образной схемы замещения, приведённые к стороне ВН.

        Продольная ветвь (R_т, X_т) — из опыта короткого замыкания (P_к, u_к);
        поперечная ветвь намагничивания на землю (G_т, B_т) — из опыта
        холостого хода (P_хх, I_хх).
        Единицы входа: S — кВА, U — кВ, P — кВт, u_к/I_хх — %. Результат — Ом и См.
        Возвращает dict {R_t, X_t, Z_t, G_t, B_t} либо None при некорректных данных.
        """
        S = self.S_nom
        U = self.U_vn
        if S <= 0 or U <= 0:
            return None

        # --- Продольная ветвь (опыт КЗ) ---
        # Полное сопротивление по u_к:  Z_т = u_к/100 · U_вн²/S_ном   (·1000 → Ом)
        Z_t = (self.u_k / 100.0) * (U ** 2) / S * 1000.0
        # Активное по потерям КЗ:       R_т = P_к · U_вн²/S_ном²       (·1000 → Ом)
        R_t = self.P_k * (U ** 2) / (S ** 2) * 1000.0
        # Реактивное:                   X_т = sqrt(Z_т² − R_т²)
        X_t = (Z_t ** 2 - R_t ** 2) ** 0.5 if Z_t > R_t else 0.0

        # --- Поперечная ветвь намагничивания (опыт ХХ) ---
        # Активная проводимость по потерям ХХ:   G_т = P_хх/U_вн²        (·1e-3 → См)
        G_t = self.P_xx / (U ** 2) * 1e-3
        # Намагничивающая мощность ХХ:           ΔQ_хх = I_хх/100 · S_ном (квар)
        Q_xx = (self.I_xx / 100.0) * S
        # Реактивная проводимость:               B_т = ΔQ_хх/U_вн²       (·1e-3 → См)
        B_t = Q_xx / (U ** 2) * 1e-3

        return {"R_t": R_t, "X_t": X_t, "Z_t": Z_t, "G_t": G_t, "B_t": B_t}

    def get_display_params(self):
        params = [f"S={self.S_nom:.0f} кВА", f"{self.U_vn:.1f}/{self.U_nn:.1f} кВ"]
        ec = self.get_equivalent_circuit()
        if ec:
            params.append(f"Zт={ec['R_t']:.2f}+j{ec['X_t']:.2f} Ом")
        return params

    def get_edit_fields(self):
        return {
            "Номинальная мощность S_ном (кВА)": self.S_nom,
            "Высшее напряжение ВН (кВ)": self.U_vn,
            "Низшее напряжение НН (кВ)": self.U_nn,
            "Напряжение КЗ u_к (%)": self.u_k,
            "Потери КЗ P_к (кВт)": self.P_k,
            "Потери ХХ P_хх (кВт)": self.P_xx,
            "Ток ХХ I_хх (%)": self.I_xx
        }

    def apply_edited_data(self, data):
        super().apply_edited_data(data)
        try:
            val_s = data.get("Номинальная мощность S_ном (кВА)")
            val_vn = data.get("Высшее напряжение ВН (кВ)")
            val_nn = data.get("Низшее напряжение НН (кВ)")
            val_uk = data.get("Напряжение КЗ u_к (%)")
            val_pk = data.get("Потери КЗ P_к (кВт)")
            val_pxx = data.get("Потери ХХ P_хх (кВт)")
            val_ixx = data.get("Ток ХХ I_хх (%)")

            if val_s is not None: self.S_nom = float(val_s)
            if val_vn is not None: self.U_vn = float(val_vn)
            if val_nn is not None: self.U_nn = float(val_nn)
            if val_uk is not None: self.u_k = float(val_uk)
            if val_pk is not None: self.P_k = float(val_pk)
            if val_pxx is not None: self.P_xx = float(val_pxx)
            if val_ixx is not None: self.I_xx = float(val_ixx)
        except ValueError:
            print("Ошибка ввода параметров Трансформатора.")


class ThreeWindingTransformerElement(SchemeElement):
    """
    Класс для представления Трехобмоточного трансформатора.
    Хранит параметры трех обмоток (ВН, СН, НН) для построения
    трехлучевой схемы замещения в СЭС.
    """

    def __init__(self, name="Трехобмоточный трансформатор", S_nom=40000.0, U_vn=110.0, U_sn=35.0, U_nn=6.3, parent=None):
        super().__init__(name, parent)
        self.S_nom = S_nom  # Номинальная мощность, кВА
        self.U_vn = U_vn  # Номинальное напряжение обмотки ВН, кВ
        self.U_sn = U_sn  # Номинальное напряжение обмотки СН, кВ
        self.U_nn = U_nn  # Номинальное напряжение обмотки НН, кВ

        # Справочные параметры для расчета сопротивлений лучей (лучи ВН, СН, НН)
        self.u_k_v_s = 10.5  # Напряжение КЗ (ВН-СН), %
        self.u_k_v_n = 17.0  # Напряжение КЗ (ВН-НН), %
        self.u_k_s_n = 6.0  # Напряжение КЗ (СН-НН), %

        self.color = QColor(220, 180, 255)  # Светло-фиолетовый цвет для выделения на схеме
        self.svg_path = "изображения/трехобмоточный трансформатор.svg"  # Путь к SVG-иконке

    def get_display_params(self):
        """Возвращает ключевые параметры для отображения под иконкой на схеме."""
        return [
            f"S = {self.S_nom:.0f} кВА",
            f"U = {self.U_vn:.1f}/{self.U_sn:.1f}/{self.U_nn:.1f} кВ"
        ]

    def get_edit_fields(self):
        """Формирует структуру полей для динамического диалога свойств GenericEditDialog."""
        return {
            "Номинальная мощность S (кВА)": self.S_nom,
            "Напряжение ВН (кВ)": self.U_vn,
            "Напряжение СН (кВ)": self.U_sn,
            "Напряжение НН (кВ)": self.U_nn,
            "Напряжение КЗ ВН-СН (%)": self.u_k_v_s,
            "Напряжение КЗ ВН-НН (%)": self.u_k_v_n,
            "Напряжение КЗ СН-НН (%)": self.u_k_s_n
        }

    def apply_edited_data(self, data):
        """Применяет отредактированные пользователем физические параметры."""
        super().apply_edited_data(data)
        try:
            s_val = data.get("Номинальная мощность S (кВА)")
            u_vn_val = data.get("Напряжение ВН (кВ)")
            u_sn_val = data.get("Напряжение СН (кВ)")
            u_nn_val = data.get("Напряжение НН (кВ)")
            uk_vs_val = data.get("Напряжение КЗ ВН-СН (%)")
            uk_vn_val = data.get("Напряжение КЗ ВН-НН (%)")
            uk_sn_val = data.get("Напряжение КЗ СН-НН (%)")

            if s_val is not None: self.S_nom = float(s_val)
            if u_vn_val is not None: self.U_vn = float(u_vn_val)
            if u_sn_val is not None: self.U_sn = float(u_sn_val)
            if u_nn_val is not None: self.U_nn = float(u_nn_val)
            if uk_vs_val is not None: self.u_k_v_s = float(uk_vs_val)
            if uk_vn_val is not None: self.u_k_v_n = float(uk_vn_val)
            if uk_sn_val is not None: self.u_k_s_n = float(uk_sn_val)

        except ValueError:
            print("Ошибка валидации параметров трехобмоточного трансформатора. Изменения отклонены.")


class SplitWindingTransformerElement(SchemeElement):
    """
    Класс для представления Трансформатора с расщеплённой обмоткой НН.
    Использует УГО трёхобмоточного трансформатора (3 пересекающихся кольца),
    но считает симметричную схему замещения через коэффициент расщепления K_расщ.
    """

    def __init__(self, name="Трансформатор с расщеп. обмоткой", S_nom=25000.0,
                 U_vn=110.0, U_nn=6.3, u_k=10.5, P_k=120.0, K_rasch=3.5, parent=None):
        super().__init__(name, parent)
        self.S_nom = S_nom  # Номинальная мощность (ВН), кВА
        self.U_vn = U_vn  # Напряжение обмотки ВН, кВ
        self.U_nn = U_nn  # Напряжение расщеплённых обмоток НН1 и НН2, кВ
        self.u_k = u_k  # Сквозное напряжение КЗ, %
        self.P_k = P_k  # Сквозные потери КЗ, кВт
        self.K_rasch = K_rasch  # Коэффициент расщепления (по умолчанию 3.5)

        self.color = QColor(180, 220, 255)  # Выделяющийся цвет для отладки без SVG
        # Используем готовую векторную графику трёхобмоточного, так как УГО совпадает
        self.svg_path = "изображения/трехобмоточный трансформатор.svg"

    def get_equivalent_circuit(self):
        """
        Расчёт параметров трёхлучевой схемы замещения (лучи ВН, НН1, НН2),
        приведённых к стороне ВН.
        Возвращает комплексные сопротивления для каждого луча.
        """
        S = self.S_nom
        U = self.U_vn
        if S <= 0 or U <= 0:
            return None

        # Суммарное (сквозное) активное и реактивное сопротивление трансформатора (Ом):
        # R_т = P_к * U_вн² / S_ном² * 1000
        R_total = self.P_k * (U ** 2) / (S ** 2) * 1000.0
        # Z_т = u_к / 100 * U_вн² / S_ном * 1000
        Z_total = (self.u_k / 100.0) * (U ** 2) / S * 1000.0
        X_total = (Z_total ** 2 - R_total ** 2) ** 0.5 if Z_total > R_total else 0.0

        # Согласно электротехнической теории для расщеплённых обмоток:
        # Сопротивление лучей НН1 и НН2: Z_нн1 = Z_нн2 = X_total * K_rasch / 2
        # Сопротивление луча ВН: Z_вн = X_total * (1 - K_rasch / 4)

        R_nn1 = R_nn2 = R_total * (self.K_rasch / 2.0)
        X_nn1 = X_nn2 = X_total * (self.K_rasch / 2.0)

        R_vn = R_total * (1.0 - self.K_rasch / 4.0)
        X_vn = X_total * (1.0 - self.K_rasch / 4.0)

        return {
            "Z_vn": complex(R_vn, X_vn),
            "Z_nn1": complex(R_nn1, X_nn1),
            "Z_nn2": complex(R_nn2, X_nn2)
        }

    def get_display_params(self):
        """Параметры под иконкой на схеме"""
        return [
            f"S = {self.S_nom:.0f} кВА",
            f"U = {self.U_vn:.1f}/{self.U_nn:.1f}/{self.U_nn:.1f} кВ",
            f"Kрасщ = {self.K_rasch:.2f}"
        ]

    def get_edit_fields(self):
        """Поля для динамического диалога свойств (двойной клик)"""
        return {
            "Номинальная мощность S (кВА)": self.S_nom,
            "Напряжение ВН (кВ)": self.U_vn,
            "Напряжение НН1=НН2 (кВ)": self.U_nn,
            "Сквозное напряжение КЗ u_к (%)": self.u_k,
            "Сквозные потери КЗ P_к (кВт)": self.P_k,
            "Коэффициент расщепления K_расщ": self.K_rasch
        }

    def apply_edited_data(self, data):
        """Применение введённых данных из диалога"""
        super().apply_edited_data(data)
        try:
            s_val = data.get("Номинальная мощность S (кВА)")
            u_vn_val = data.get("Напряжение ВН (кВ)")
            u_nn_val = data.get("Напряжение НН1=НН2 (кВ)")
            uk_val = data.get("Сквозное напряжение КЗ u_к (%)")
            pk_val = data.get("Сквозные потери КЗ P_к (кВт)")
            k_val = data.get("Коэффициент расщепления K_расщ")

            if s_val is not None: self.S_nom = float(s_val)
            if u_vn_val is not None: self.U_vn = float(u_vn_val)
            if u_nn_val is not None: self.U_nn = float(u_nn_val)
            if uk_val is not None: self.u_k = float(uk_val)
            if pk_val is not None: self.P_k = float(pk_val)
            if k_val is not None: self.K_rasch = float(k_val)
        except ValueError:
            print("Ошибка валидации параметров трансформатора с расщеплённой обмоткой.")

class Sync_MotorElement(SchemeElement):
    """Элемент: Электродвигатель"""

    def __init__(self, name="Двигатель", P_nom=1200.0, U_nom=6.0, cos_phi=0.86, K_p=6.0, parent=None):
        super().__init__(name, parent)
        self.P_nom = P_nom  # Номинальная мощность, кВт
        self.U_nom = U_nom  # Номинальное напряжение, кВ
        self.cos_phi = cos_phi  # Коэффициент мощности
        self.K_p = K_p  # Кратность пускового тока
        self.color = QColor(250, 100, 100)  # Красный дефолтный цвет
        self.svg_path = "изображения/синхронный двигатель.svg"

    def get_display_params(self):
        return [f"P={self.P_nom:.0f} кВт", f"cosφ={self.cos_phi:.2f}"]

    def get_edit_fields(self):
        return {
            "Номинальная мощность P_ном (кВт)": self.P_nom,
            "Номинальное напряжение U_ном (кВ)": self.U_nom,
            "Коэффициент мощности cos φ": self.cos_phi,
            "Кратность пускового тока Iпуск/Iном": self.K_p
        }

    def apply_edited_data(self, data):
        super().apply_edited_data(data)
        try:
            val_p = data.get("Номинальная мощность P_ном (кВт)")
            val_u = data.get("Номинальное напряжение U_ном (кВ)")
            val_c = data.get("Коэффициент мощности cos φ")
            val_k = data.get("Кратность пускового тока Iпуск/Iном")

            if val_p is not None: self.P_nom = float(val_p)
            if val_u is not None: self.U_nom = float(val_u)
            if val_c is not None: self.cos_phi = float(val_c)
            if val_k is not None: self.K_p = float(val_k)
        except ValueError:
            print("Ошибка ввода параметров Двигателя.")


class Async_MotorElement(SchemeElement):
    """
    Класс для представления Асинхронного Двигателя (АД) СЭС.
    Содержит физические параметры для расчета режимов и пуска.
    """

    def __init__(self, name="Асинхронный двигатель", P_nom=110.0, U_nom=0.4, cos_phi=0.85,
                 K_p=7.0, r1=0.02, r2=0.025, x1=0.08, x2=0.08, s=0.025, parent=None):
        super().__init__(name, parent)
        self.P_nom = P_nom  # Номинальная активная мощность, кВт
        self.U_nom = U_nom  # Номинальное линейное напряжение, кВ
        self.cos_phi = cos_phi  # Номинальный коэффициент мощности
        self.K_p = K_p  # Кратность пускового тока I_пуск/I_ном (глава 1 относит к АД)
        self.r1 = r1  # Активное сопротивление статора, Ом
        self.r2 = r2  # Приведённое активное сопротивление ротора, Ом
        self.x1 = x1  # Реактивное сопротивление рассеяния статора, Ом
        self.x2 = x2  # Приведённое реактивное сопротивление рассеяния ротора, Ом
        self.s = s  # Номинальное скольжение, о.е.
        self.color = QColor(100, 200, 255)
        self.svg_path = "изображения/Асинхронный двигатель.svg"  # Путь к SVG-иконке по ГОСТ

    def get_equivalent_circuit(self):
        """Параметры Т-образной схемы замещения (упрощённой, без ветви намагничивания).

        Продольно: сопротивление статора r1+jx1 и приведённого ротора r2/s+jx2.
        Возвращает полное сопротивление при текущем скольжении (Z_s) и в пусковом
        режиме s=1 (Z_start, ротор «закорочен»). Единицы — Ом.
        Возвращает dict {Z_s, Z_start} либо None при нулевом скольжении.
        """
        if self.s == 0:
            return None
        # Сопротивление при номинальном скольжении s
        Z_s = complex(self.r1 + self.r2 / self.s, self.x1 + self.x2)
        # Пусковой режим (s = 1)
        Z_start = complex(self.r1 + self.r2, self.x1 + self.x2)
        return {"Z_s": Z_s, "Z_start": Z_start}

    def get_display_params(self):
        """Возвращает параметры для вывода в виде текстовых строк под иконкой."""
        params = [
            f"P = {self.P_nom:.1f} кВт",
            f"U = {self.U_nom:.2f} кВ",
            f"cos φ = {self.cos_phi:.2f}",
            f"s = {self.s:.3f}, kп = {self.K_p:.1f}"
        ]
        ec = self.get_equivalent_circuit()
        if ec:
            zp = ec["Z_start"]
            params.append(f"Zпуск={zp.real:.3f}+j{zp.imag:.3f} Ом")
        return params

    def get_edit_fields(self):
        """Определяет поля и их текущие значения для динамического диалога свойств."""
        return {
            "Номинальная мощность P (кВт)": self.P_nom,
            "Номинальное напряжение U (кВ)": self.U_nom,
            "Коэффициент мощности cos φ": self.cos_phi,
            "Кратность пускового тока k_п (Iпуск/Iном)": self.K_p,
            "Сопротивление статора r1 (Ом)": self.r1,
            "Сопротивление ротора r2 (Ом)": self.r2,
            "Реактивность статора x1 (Ом)": self.x1,
            "Реактивность ротора x2 (Ом)": self.x2,
            "Скольжение s (о.е.)": self.s
        }

    def apply_edited_data(self, data):
        """Безопасно применяет измененные пользователем данные из диалога."""
        super().apply_edited_data(data)
        try:
            p_val = data.get("Номинальная мощность P (кВт)")
            u_val = data.get("Номинальное напряжение U (кВ)")
            cos_val = data.get("Коэффициент мощности cos φ")
            kp_val = data.get("Кратность пускового тока k_п (Iпуск/Iном)")
            r1_val = data.get("Сопротивление статора r1 (Ом)")
            r2_val = data.get("Сопротивление ротора r2 (Ом)")
            x1_val = data.get("Реактивность статора x1 (Ом)")
            x2_val = data.get("Реактивность ротора x2 (Ом)")
            s_val = data.get("Скольжение s (о.е.)")

            if p_val is not None:
                self.P_nom = float(p_val)
            if u_val is not None:
                self.U_nom = float(u_val)
            if cos_val is not None:
                self.cos_phi = float(cos_val)
            if kp_val is not None:
                self.K_p = float(kp_val)
            if r1_val is not None:
                self.r1 = float(r1_val)
            if r2_val is not None:
                self.r2 = float(r2_val)
            if x1_val is not None:
                self.x1 = float(x1_val)
            if x2_val is not None:
                self.x2 = float(x2_val)
            if s_val is not None:
                self.s = float(s_val)

        except ValueError:
            print("Ошибка ввода параметров асинхронного двигателя. Изменения не сохранены.")


class BusbarElement(SchemeElement):
    """
    Класс Шины (Узла расчетной схемы) с поддержкой изменения длины (растягивания).
    """

    def __init__(self, name="Шина", U_nom=10.0, parent=None):
        super().__init__(name, parent)
        self.U_nom = U_nom  # Номинальное напряжение шины, кВ
        self.connected_branches = []  # Список линий/трансформаторов, подключенных к шине
        # Начальная геометрия шины
        self.width = 160
        self.height = 10
        self.rect = QRectF(-self.width / 2, -self.height / 2, self.width, self.height)

        # Переменные для отслеживания процесса растягивания
        self.is_resizing = False
        self.resize_edge = None  # Может быть 'left' или 'right'
        self.min_width = 40  # Минимальная длина шины, чтобы не сжать в точку

        self.color = QColor(30, 30, 30)
        self.connected_elements = []

        # Разрешаем элементу отслеживать движение мыши, даже если кнопки не нажаты
        self.setAcceptHoverEvents(True)

    def register_branch(self, branch):
        if branch not in self.connected_branches:
            self.connected_branches.append(branch)

    def unregister_branch(self, branch):
        if branch in self.connected_branches:
            self.connected_branches.remove(branch)

    def boundingRect(self):
        """Определяет границы элемента для QGraphicsScene (с запасом под текст и рамку)."""
        return self.rect.adjusted(-60, -30, 60, 30)

    def get_display_params(self):
        return [f"U = {self.U_nom:.1f} кВ"]

    def get_edit_fields(self):
        return {
            "Номинальное напряжение U (кВ)": self.U_nom,
            "Длина шины (пикс)": self.width
        }

    def apply_edited_data(self, data):
        super().apply_edited_data(data)
        try:
            u_val = data.get("Номинальное напряжение U (кВ)")
            w_val = data.get("Длина шины (пикс)")

            if u_val is not None: self.U_nom = float(u_val)
            if w_val is not None:
                self.prepareGeometryChange()
                self.width = max(self.min_width, float(w_val))
                self.rect = QRectF(-self.width / 2, -self.height / 2, self.width, self.height)
        except ValueError:
            print("Ошибка валидации параметров шины.")

    # --- ЛОГИКА ИНТЕРАКТИВНОГО РАСТЯГИВАНИЯ МЫШКОЙ ---

    def hoverMoveEvent(self, event):
        """Меняет курсор мыши на стрелочки изменения размера при наведении на края."""
        pos_x = event.pos().x()
        # Определяем зоны чувствительности на краях шины (5 пикселей от левого и правого края)
        margin = 6

        if abs(pos_x - self.rect.left()) < margin:
            self.setCursor(QCursor(Qt.SizeHorCursor))  # Горизонтальные стрелочки <- ->
        elif abs(pos_x - self.rect.right()) < margin:
            self.setCursor(QCursor(Qt.SizeHorCursor))
        else:
            self.setCursor(QCursor(Qt.ArrowCursor))  # Обычная стрелка
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent):
        """Проверяет, нажал ли пользователь на край для изменения размера или на центр для перемещения."""
        if event.button() == Qt.LeftButton:
            pos_x = event.pos().x()
            margin = 6

            if abs(pos_x - self.rect.left()) < margin:
                self.is_resizing = True
                self.resize_edge = 'left'
                event.accept()
                return  # Прерываем, чтобы не сработал стандартный перетаскиватель QGraphicsItem
            elif abs(pos_x - self.rect.right()) < margin:
                self.is_resizing = True
                self.resize_edge = 'right'
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent):
        """Динамически пересчитывает ширину шины при перетаскивании края."""
        if self.is_resizing:
            # Важно уведомить сцену, что геометрия объекта сейчас изменится
            self.prepareGeometryChange()

            current_pos = event.pos().x()

            if self.resize_edge == 'right':
                # Вычисляем новую ширину на основе смещения от центра (координата 0)
                new_width = max(self.min_width, current_pos * 2)
                self.width = new_width
            elif self.resize_edge == 'left':
                # Для левого края смещение будет отрицательным
                new_width = max(self.min_width, -current_pos * 2)
                self.width = new_width

            # Перестраиваем прямоугольник шины симметрично относительно её центра
            self.rect = QRectF(-self.width / 2, -self.height / 2, self.width, self.height)
            self.update()  # Перерисовываем элемент
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent):
        """Сбрасывает флаг изменения размера при отпускании кнопки мыши."""
        if self.is_resizing:
            self.is_resizing = False
            self.resize_edge = None
            self.setCursor(QCursor(Qt.ArrowCursor))
            event.accept()
        super().mouseReleaseEvent(event)

    # --- ОТРИСОВКА ---

    def paint(self, painter: QPainter, option, widget=None):
        painter.save()

        # 1. Рамка выделения
        if self.isSelected():
            painter.setPen(QPen(QColor(0, 120, 215), 2, Qt.DashLine))
            painter.setBrush(QBrush(QColor(200, 230, 255, 60)))
            painter.drawRect(self.rect.adjusted(-4, -4, 4, 4))

            # Дополнительно подсветим края маленькими точками, показывая, что за них можно тянуть
            painter.setPen(QPen(QColor(0, 120, 215), 1))
            painter.setBrush(QBrush(QColor(0, 120, 215)))
            painter.drawEllipse(QPointF(self.rect.left(), 0), 3, 3)
            painter.drawEllipse(QPointF(self.rect.right(), 0), 3, 3)

        # 2. Тело шины
        painter.setPen(QPen(self.color, 1))
        painter.setBrush(QBrush(self.color))
        painter.drawRect(self.rect)

        # 3. Текст
        painter.setPen(QPen(Qt.black))
        font = painter.font()
        font.setPointSize(9)
        painter.setFont(font)

        name_rect = QRectF(self.rect.left() - 50, self.rect.top() - 22, self.rect.width() + 100, 18)
        painter.drawText(name_rect, Qt.AlignCenter, self.name)

        display_params = self.get_display_params()
        if display_params:
            params_text = ", ".join(display_params)
            params_rect = QRectF(self.rect.left() - 50, self.rect.bottom() + 5, self.rect.width() + 100, 18)
            painter.drawText(params_rect, Qt.AlignCenter, params_text)

        painter.restore()


# --- 2. Классы ветвей СЭС (линии электропередачи как рёбра графа) ---

class LineBranch(QGraphicsItem):
    """Базовый класс ветви-линии (ребро графа схемы замещения).

    Хранит концевые узлы, геометрию, отрисовку линии и подпись, общие для
    любых линий. Конкретный тип (кабельная / воздушная) задаётся наследником:
    он определяет набор параметров, цвет и буквенное обозначение.
    """

    type_name = "Линия"     # читаемое имя типа
    type_prefix = "Л"       # буквенный префикс в подписи на схеме
    line_color = "#2E7D32"  # цвет начертания по умолчанию

    def __init__(self, node_from, node_to, parent=None):
        super().__init__(parent)
        # Электротехническая топология: узлы начала и конца ветви
        self.node_from = node_from
        self.node_to = node_to

        # Физические параметры конкретной линии задаёт наследник
        self.parameters = self.default_parameters()

        self.setZValue(0)  # Линия всегда под иконками узлов
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

        # Регистрируем связь в концевых элементах для сбора топологии
        if hasattr(self.node_from, 'connections'):
            self.node_from.connections.add(self)
        if hasattr(self.node_to, 'connections'):
            self.node_to.connections.add(self)

        self.updatePosition()

    # --- Контракт, переопределяемый наследниками ---

    def default_parameters(self):
        """Упорядоченный словарь параметров линии. Переопределяется наследником."""
        return {"Длина, км": 1.0}

    def get_impedance(self):
        """Продольное сопротивление ветви Z = R + jX (Ом), где R = r0*L, X = x0*L."""
        try:
            L = float(self.parameters.get("Длина, км", 0.0))
            r0 = float(self.parameters.get("r0, Ом/км", 0.0))
            x0 = float(self.parameters.get("x0, Ом/км", 0.0))
        except (TypeError, ValueError):
            return complex(0.0, 0.0)
        return complex(r0 * L, x0 * L)

    def get_label(self):
        """Текст подписи в середине ветви."""
        return f"{self.type_prefix} {self.parameters.get('Длина, км', 0)} км"

    # --- Геометрия и отрисовка (общие для всех линий) ---

    def updatePosition(self):
        """Вызывается автоматически при перемещении концевых узлов."""
        self.prepareGeometryChange()
        self.update()

    def boundingRect(self):
        p1 = self.node_from.scenePos()
        p2 = self.node_to.scenePos()
        # Прямоугольник между точками + запас, чтобы линия не оставляла «шлейфов»
        return QRectF(p1, p2).normalized().adjusted(-10, -10, 10, 10)

    def paint(self, painter, option, widget=None):
        p1 = self.node_from.scenePos()
        p2 = self.node_to.scenePos()

        if self.isSelected():
            pen = QPen(QColor("#1565C0"), 3, Qt.DashLine)  # Синий пунктир при выделении
        else:
            pen = QPen(QColor(self.line_color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

        painter.setPen(pen)
        painter.drawLine(p1, p2)

        # Подпись (тип + длина) в середине ветви
        mid_point = (p1 + p2) / 2
        painter.setPen(QColor("#333333"))
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        painter.drawText(mid_point + QPointF(10, -5), self.get_label())

    # --- Редактирование параметров ---

    def mouseDoubleClickEvent(self, event):
        """Диалог редактирования параметров линии (строится из self.parameters)."""
        dialog = QDialog()
        dialog.setWindowTitle(f"Параметры: {self.type_name}")
        layout = QFormLayout(dialog)

        inputs = {}
        for key, value in self.parameters.items():
            line_edit = QLineEdit(str(value))
            layout.addRow(QLabel(key), line_edit)
            inputs[key] = line_edit

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        layout.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        if dialog.exec() == QDialog.Accepted:
            for key, w in inputs.items():
                text = w.text().strip()
                try:
                    # Числовые поля; запятая как десятичный разделитель тоже принимается
                    self.parameters[key] = float(text.replace(",", "."))
                except ValueError:
                    self.parameters[key] = text  # Текстовое поле (например, марка кабеля)
            self.update()

    def contextMenuEvent(self, event):
        menu = QMenu()
        action_edit = menu.addAction("Свойства линии")
        action_delete = menu.addAction("Удалить линию")
        selected_action = menu.exec(QCursor.pos())
        if selected_action == action_edit:
            self.mouseDoubleClickEvent(None)
        elif selected_action == action_delete:
            self.delete_safely()

    def delete_safely(self):
        # Безопасно удаляем ссылки из смежных узлов
        if self in self.node_from.connections:
            self.node_from.connections.remove(self)
        if self in self.node_to.connections:
            self.node_to.connections.remove(self)
        if self.scene():
            self.scene().removeItem(self)


class CableLine(LineBranch):
    """Кабельная линия (КЛ): продольные параметры r0, x0; без поперечной проводимости."""

    type_name = "Кабельная линия"
    type_prefix = "КЛ"
    line_color = "#2E7D32"  # Тёмно-зелёный, сплошной

    def default_parameters(self):
        return {
            "Марка кабеля": "ААШв 3х120",
            "Длина, км": 1.5,
            "r0, Ом/км": 0.258,
            "x0, Ом/км": 0.08,
        }

    def get_label(self):
        marka = self.parameters.get("Марка кабеля", "")
        return f"КЛ {marka} ({self.parameters.get('Длина, км', 0)} км)"


class OverheadLine(LineBranch):
    """Воздушная линия (ВЛ): продольные r0, x0 и поперечная ёмкостная проводимость b0.

    Именно наличие b0 (П-образная модель) отличает ВЛ от кабеля и даёт вклад
    в диагональные элементы Y_bus.
    """

    type_name = "Воздушная линия"
    type_prefix = "ВЛ"
    line_color = "#1565C0"  # Синий, чтобы визуально отличать от кабеля

    def default_parameters(self):
        return {
            "Длина, км": 10.0,
            "r0, Ом/км": 0.118,
            "x0, Ом/км": 0.4,
            "b0, См/км": 2.7e-6,
        }

    def get_susceptance(self):
        """Полная поперечная (ёмкостная) проводимость ветви B = b0 * L (См)."""
        try:
            L = float(self.parameters.get("Длина, км", 0.0))
            b0 = float(self.parameters.get("b0, См/км", 0.0))
        except (TypeError, ValueError):
            return 0.0
        return b0 * L

    def get_label(self):
        return f"ВЛ {self.parameters.get('Длина, км', 0)} км"

# --- 3. Класс Графической Сцены ---

class SchemeScene(QGraphicsScene):
    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main_window = main_window  # Ссылка на главное окно для получения активного типа
        self.setSceneRect(-1000, -1000, 2000, 2000)
        self.connecting_mode = False
        self.start_element = None
        self.line_type = CableLine  # тип линии, которой выполняется текущее соединение

    def start_connection_mode(self, element, line_cls=CableLine):
        self.start_element = element
        self.connecting_mode = True
        self.line_type = line_cls
        print(f"Режим соединения ({line_cls.type_name}) активен для {element.name}")

    def mousePressEvent(self, event):
        # 1. Режим создания связей между элементами
        if self.connecting_mode and event.button() == Qt.LeftButton:
            item = self.itemAt(event.scenePos(), self.views()[0].transform())
            if isinstance(item, SchemeElement) and item != self.start_element:
                new_conn = self.line_type(self.start_element, item)
                self.addItem(new_conn)
                self.connecting_mode = False
                self.start_element = None
                return
            else:
                self.connecting_mode = False
                self.start_element = None
                print("Режим соединения отменен.")

        # 2. Режим добавления новых элементов по клику
        elif event.button() == Qt.LeftButton and self.main_window.active_element_type is not None:
            elements_count = len([i for i in self.items() if isinstance(i, SchemeElement)]) + 1
            cls = self.main_window.active_element_type
            new_el = cls(name=f"E{elements_count}")



            new_el.setPos(event.scenePos())
            self.addItem(new_el)
            return

        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        item = self.itemAt(event.scenePos(), self.views()[0].transform())
        if item:
            super().contextMenuEvent(event)
            return

        menu = QMenu()
        #add_menu = menu.addMenu("Добавить элемент")
        #action = menu.exec(event.screenPos())



# --- 4. Диалог редактирования ---

class GenericEditDialog(QDialog):
    def __init__(self, element, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Параметры: {element.name}")
        self.fields = {}
        layout = QFormLayout(self)

        self.name_input = QLineEdit(element.name)
        layout.addRow("Имя в схеме:", self.name_input)

        for key, value in element.get_edit_fields().items():
            widget = QLineEdit(str(value))
            layout.addRow(QLabel(key + ":"), widget)
            self.fields[key] = widget

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def get_data(self):
        data = {'name': self.name_input.text().strip()}
        for key, w in self.fields.items():
            data[key] = w.text().strip()
        return data


# --- 5. Основное Окно Приложения ---

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Графическая среда для Схем Замещения (Демо)")
        self.setGeometry(100, 100, 900, 650)

        self.active_element_type = None

        # Теперь передаем self (MainWindow) внутрь сцены, чтобы у нее был доступ к active_element_type
        self.scheme_scene = SchemeScene(self)

        self.view = QGraphicsView(self.scheme_scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setDragMode(QGraphicsView.RubberBandDrag)

        self.top_tab_widget = QTabWidget()
        self.top_tab_widget.setFixedHeight(85)

        self.init_elements_tab()
        self.init_stub_tab("Расчет режимов")
        self.init_stub_tab("Короткие замыкания")
        self.init_calculation_tab()

        main_layout = QVBoxLayout()
        main_layout.addWidget(self.top_tab_widget)
        main_layout.addWidget(self.view)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        central_widget = QWidget()
        central_widget.setLayout(main_layout)
        self.setCentralWidget(central_widget)

    def init_elements_tab(self):
        elements_widget = QWidget()
        layout = QHBoxLayout(elements_widget)
        layout.setAlignment(Qt.AlignLeft)
        layout.setContentsMargins(10, 5, 10, 5)

        buttons_data = [
            ("Источник питания", PowerSystemElement),
            ("Трансформатор двухобмоточный", TransformerElement),
            ("Трансформатор трехобмоточный", ThreeWindingTransformerElement),
            ("Электродвигатель", SchemeElement),
            ("Синхронный двигатель", Sync_MotorElement),
            ("Асинхронный двигатель", Async_MotorElement),
            ("Система шин", BusbarElement),
            ("Трансформатор с расщеп. обм.", SplitWindingTransformerElement),

        ]

        for name, element_class in buttons_data:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.clicked.connect(lambda checked, cls=element_class: self.set_active_element(cls))
            layout.addWidget(btn)

        reset_btn = QPushButton("Курсор (Выбор)")
        reset_btn.setCheckable(True)
        reset_btn.setChecked(True)
        reset_btn.setAutoExclusive(True)
        reset_btn.clicked.connect(lambda: self.set_active_element(None))
        layout.addWidget(reset_btn)

        self.top_tab_widget.addTab(elements_widget, "Элементы схемы")

    def init_calculation_tab(self):
        """Вкладка управления топологическими / электротехническими расчётами."""
        calc_widget = QWidget()
        layout = QVBoxLayout(calc_widget)

        btn_calc = QPushButton("Сформировать матрицу инцидентности и Y_bus")
        btn_calc.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        btn_calc.clicked.connect(self.run_topological_calculation)
        layout.addWidget(btn_calc)

        self.top_tab_widget.addTab(calc_widget, "Расчётный модуль")

        # Отдельное растягиваемое окно для вывода матриц (создаётся один раз)
        self.report_window = None

    def _show_report_window(self, text):
        """Показывает отчёт в отдельном свободно изменяемом по размеру окне."""
        if self.report_window is None:
            self.report_window = QDialog(self)
            self.report_window.setWindowTitle("Топологические матрицы СЭС")
            self.report_window.setSizeGripEnabled(True)   # уголок для растягивания
            self.report_window.resize(820, 600)
            dlg_layout = QVBoxLayout(self.report_window)
            self.matrix_output = QTextEdit()
            self.matrix_output.setReadOnly(True)
            self.matrix_output.setLineWrapMode(QTextEdit.NoWrap)  # длинные строки матриц не переносим
            self.matrix_output.setFontFamily("Courier New")
            dlg_layout.addWidget(self.matrix_output)

        self.matrix_output.setText(text)
        self.report_window.show()
        self.report_window.raise_()
        self.report_window.activateWindow()

    @staticmethod
    def _format_complex_matrix(M, labels):
        """Печать комплексной матрицы с подписями строк."""
        out = []
        for i in range(M.shape[0]):
            row = "  ".join(f"{v.real:+7.3f}{v.imag:+7.3f}j" for v in M[i])
            name = labels[i].name if i < len(labels) else str(i)
            out.append(f"{name:>14} | {row}")
        return "\n".join(out)

    def run_topological_calculation(self):
        """Формирование матрицы инцидентности A и узловой матрицы проводимостей Y_bus.

        Топологическая модель:
            * узлы   — это шины (BusbarElement);
            * ветви  — линии (LineBranch: кабельная/воздушная), соединяющие две шины;
            * ориентация ветви: node_from (+1) -> node_to (-1).
        """
        # ВАЖНО: сцена хранится в self.scheme_scene, а не в self.scene
        items = self.scheme_scene.items()

        buses = [it for it in items if isinstance(it, BusbarElement)]
        branches = [it for it in items if isinstance(it, LineBranch)]

        if len(buses) < 2 or len(branches) < 1:
            QMessageBox.warning(
                self, "Внимание",
                "На схеме должно быть минимум 2 шины и 1 соединяющая их линия."
            )
            return

        # Стабильная (воспроизводимая) нумерация узлов — по имени
        buses.sort(key=lambda b: b.name)
        bus_index = {b: i for i, b in enumerate(buses)}
        num_nodes = len(buses)

        # Оставляем только ветви, оба конца которых — шины
        valid_branches, skipped = [], []
        for br in branches:
            if br.node_from in bus_index and br.node_to in bus_index:
                valid_branches.append(br)
            else:
                skipped.append(br)

        if not valid_branches:
            QMessageBox.warning(
                self, "Внимание",
                "Ни одна линия не соединяет две шины.\n"
                "Матрица инцидентности строится только для ветвей между узлами-шинами."
            )
            return

        num_branches = len(valid_branches)

        # 1. Полная (первая) матрица инцидентности A: узлы x ветви
        A = np.zeros((num_nodes, num_branches), dtype=int)
        for j, br in enumerate(valid_branches):
            A[bus_index[br.node_from], j] = 1
            A[bus_index[br.node_to], j] = -1

        # 2. Диагональная матрица проводимостей ветвей Y_v = diag(1/Z)
        Y_v = np.zeros((num_branches, num_branches), dtype=complex)
        for j, br in enumerate(valid_branches):
            z = br.get_impedance()
            Y_v[j, j] = (1.0 / z) if z != 0 else 0.0

        # 3. Индефинитная узловая матрица проводимостей Y = A * Y_v * A^T
        Y_bus = A @ Y_v @ A.T

        # Опорный (балансирующий) узел: пока берётся первый по имени.
        # (Ручной флаг is_slack временно убран — к выбору опорного узла вернёмся позже.)
        slack_idx = 0

        # Приведённая (определённая) матрица — без строки/столбца опорного узла
        keep = [i for i in range(num_nodes) if i != slack_idx]
        Y_reduced = Y_bus[np.ix_(keep, keep)] if keep else Y_bus

        # --- Формирование отчёта ---
        rep = []
        rep.append("=" * 64)
        rep.append("   ТОПОЛОГИЧЕСКИЕ МАТРИЦЫ СХЕМЫ ЗАМЕЩЕНИЯ")
        rep.append("=" * 64)
        rep.append(f"\nУзлов (шин): {num_nodes} | Ветвей (линий): {num_branches}")
        if skipped:
            rep.append(f"Пропущено линий (концы не являются шинами): {len(skipped)}")
        rep.append(f"Опорный узел: {buses[slack_idx].name}\n")

        rep.append("Нумерация узлов:")
        for i, b in enumerate(buses):
            rep.append(f"  {i}: {b.name}")
        rep.append("")

        rep.append("Нумерация ветвей (ориентация from -> to):")
        for j, br in enumerate(valid_branches):
            z = br.get_impedance()
            rep.append(
                f"  {j}: {br.node_from.name} -> {br.node_to.name}"
                f"  [{br.type_name}]   Z = {z.real:.3f}{z.imag:+.3f}j Ом"
            )
        rep.append("")

        rep.append("1. МАТРИЦА ИНЦИДЕНТНОСТИ A (строки - узлы, столбцы - ветви):")
        rep.append(str(A))
        rep.append("")

        rep.append("2. УЗЛОВАЯ МАТРИЦА ПРОВОДИМОСТЕЙ Y_bus = A * Y_v * A^T (См):")
        rep.append(self._format_complex_matrix(Y_bus, buses))
        rep.append("")

        rep.append(f"3. ПРИВЕДЁННАЯ Y (без опорного узла «{buses[slack_idx].name}»):")
        reduced_labels = [buses[i] for i in keep]
        rep.append(self._format_complex_matrix(Y_reduced, reduced_labels))

        self._show_report_window("\n".join(rep))

    def init_stub_tab(self, tab_name):
        stub = QWidget()
        layout = QHBoxLayout(stub)
        layout.addWidget(QLabel(f"Интерфейс расчетного модуля '{tab_name}' появится позже..."))
        self.top_tab_widget.addTab(stub, tab_name)

    def set_active_element(self, element_class):
        self.active_element_type = element_class


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())