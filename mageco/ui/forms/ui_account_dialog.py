# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'account_dialog.ui'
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
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QDialog,
    QDialogButtonBox, QLabel, QLineEdit, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

class Ui_AccountDialog(object):
    def setupUi(self, AccountDialog):
        if not AccountDialog.objectName():
            AccountDialog.setObjectName(u"AccountDialog")
        AccountDialog.resize(420, 280)
        self.verticalLayout = QVBoxLayout(AccountDialog)
        self.verticalLayout.setSpacing(12)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.label_name = QLabel(AccountDialog)
        self.label_name.setObjectName(u"label_name")

        self.verticalLayout.addWidget(self.label_name)

        self.name_input = QLineEdit(AccountDialog)
        self.name_input.setObjectName(u"name_input")

        self.verticalLayout.addWidget(self.name_input)

        self.label_bank = QLabel(AccountDialog)
        self.label_bank.setObjectName(u"label_bank")

        self.verticalLayout.addWidget(self.label_bank)

        self.bank_combo = QComboBox(AccountDialog)
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.addItem("")
        self.bank_combo.setObjectName(u"bank_combo")
        self.bank_combo.setEditable(True)

        self.verticalLayout.addWidget(self.bank_combo)

        self.label_type = QLabel(AccountDialog)
        self.label_type.setObjectName(u"label_type")

        self.verticalLayout.addWidget(self.label_type)

        self.type_combo = QComboBox(AccountDialog)
        self.type_combo.setObjectName(u"type_combo")

        self.verticalLayout.addWidget(self.type_combo)

        self.label_number = QLabel(AccountDialog)
        self.label_number.setObjectName(u"label_number")

        self.verticalLayout.addWidget(self.label_number)

        self.number_input = QLineEdit(AccountDialog)
        self.number_input.setObjectName(u"number_input")

        self.verticalLayout.addWidget(self.number_input)

        self.verticalSpacer = QSpacerItem(20, 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout.addItem(self.verticalSpacer)

        self.buttonBox = QDialogButtonBox(AccountDialog)
        self.buttonBox.setObjectName(u"buttonBox")
        self.buttonBox.setOrientation(Qt.Horizontal)
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.verticalLayout.addWidget(self.buttonBox)


        self.retranslateUi(AccountDialog)
        self.buttonBox.accepted.connect(AccountDialog.accept)
        self.buttonBox.rejected.connect(AccountDialog.reject)

        QMetaObject.connectSlotsByName(AccountDialog)
    # setupUi

    def retranslateUi(self, AccountDialog):
        AccountDialog.setWindowTitle(QCoreApplication.translate("AccountDialog", u"Ajouter / Modifier un compte", None))
        self.label_name.setText(QCoreApplication.translate("AccountDialog", u"Nom du compte (ex: Compte Courant Principal) :", None))
        self.name_input.setPlaceholderText(QCoreApplication.translate("AccountDialog", u"ex: Courant Principal", None))
        self.label_bank.setText(QCoreApplication.translate("AccountDialog", u"\u00c9tablissement bancaire :", None))
        self.bank_combo.setItemText(0, QCoreApplication.translate("AccountDialog", u"Cr\u00e9dit Mutuel", None))
        self.bank_combo.setItemText(1, QCoreApplication.translate("AccountDialog", u"Soci\u00e9t\u00e9 G\u00e9n\u00e9rale", None))
        self.bank_combo.setItemText(2, QCoreApplication.translate("AccountDialog", u"CCF", None))
        self.bank_combo.setItemText(3, QCoreApplication.translate("AccountDialog", u"N26", None))
        self.bank_combo.setItemText(4, QCoreApplication.translate("AccountDialog", u"Boursorama", None))
        self.bank_combo.setItemText(5, QCoreApplication.translate("AccountDialog", u"Fortuneo", None))
        self.bank_combo.setItemText(6, QCoreApplication.translate("AccountDialog", u"Autre banque", None))

        self.label_type.setText(QCoreApplication.translate("AccountDialog", u"Type de compte :", None))
        self.label_number.setText(QCoreApplication.translate("AccountDialog", u"Num\u00e9ro de compte / IBAN (optionnel) :", None))
        self.number_input.setPlaceholderText(QCoreApplication.translate("AccountDialog", u"FR76...", None))
    # retranslateUi

