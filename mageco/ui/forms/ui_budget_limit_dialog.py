# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'budget_limit_dialog.ui'
##
## Created by: Qt User Interface Compiler version 6.12.0
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QLabel, QSizePolicy, QSpacerItem,
    QVBoxLayout, QWidget)

class Ui_BudgetLimitDialog(object):
    def setupUi(self, BudgetLimitDialog):
        if not BudgetLimitDialog.objectName():
            BudgetLimitDialog.setObjectName(u"BudgetLimitDialog")
        BudgetLimitDialog.resize(360, 160)
        self.verticalLayout = QVBoxLayout(BudgetLimitDialog)
        self.verticalLayout.setSpacing(12)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.category_label = QLabel(BudgetLimitDialog)
        self.category_label.setObjectName(u"category_label")
        self.category_label.setWordWrap(True)

        self.verticalLayout.addWidget(self.category_label)

        self.spin_limit = QDoubleSpinBox(BudgetLimitDialog)
        self.spin_limit.setObjectName(u"spin_limit")
        self.spin_limit.setDecimals(2)
        self.spin_limit.setMaximum(100000.000000000000000)

        self.verticalLayout.addWidget(self.spin_limit)

        self.verticalSpacer = QSpacerItem(20, 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout.addItem(self.verticalSpacer)

        self.buttonBox = QDialogButtonBox(BudgetLimitDialog)
        self.buttonBox.setObjectName(u"buttonBox")
        self.buttonBox.setOrientation(Qt.Horizontal)
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.verticalLayout.addWidget(self.buttonBox)


        self.retranslateUi(BudgetLimitDialog)
        self.buttonBox.accepted.connect(BudgetLimitDialog.accept)
        self.buttonBox.rejected.connect(BudgetLimitDialog.reject)

        QMetaObject.connectSlotsByName(BudgetLimitDialog)
    # setupUi

    def retranslateUi(self, BudgetLimitDialog):
        BudgetLimitDialog.setWindowTitle(QCoreApplication.translate("BudgetLimitDialog", u"D\u00e9finir le plafond de budget", None))
        self.category_label.setText(QCoreApplication.translate("BudgetLimitDialog", u"Plafond mensuel allou\u00e9 :", None))
        self.spin_limit.setSuffix(QCoreApplication.translate("BudgetLimitDialog", u" \u20ac", None))
    # retranslateUi

