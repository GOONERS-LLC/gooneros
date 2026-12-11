#include "ui/SettingsDialog.h"

#include "app/AppConfig.h"
#include "app/Autostart.h"
#include "app/ModelCatalog.h"
#include "app/ModelManager.h"

#include <QAudioDevice>
#include <QCheckBox>
#include <QColorDialog>
#include <QComboBox>
#include <QDialogButtonBox>
#include <QFileDialog>
#include <QFormLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QKeySequence>
#include <QKeySequenceEdit>
#include <QLabel>
#include <QLineEdit>
#include <QMediaDevices>
#include <QPushButton>
#include <QSpinBox>
#include <QTableWidget>
#include <QTabWidget>
#include <QVBoxLayout>

namespace {

// A practical subset of whisper.cpp's language table.
const QList<QPair<QString, QString>> kLanguages = {
    { QString(), QStringLiteral("Auto-detect") },
    { QStringLiteral("en"), QStringLiteral("English") },
    { QStringLiteral("es"), QStringLiteral("Spanish") },
    { QStringLiteral("fr"), QStringLiteral("French") },
    { QStringLiteral("de"), QStringLiteral("German") },
    { QStringLiteral("it"), QStringLiteral("Italian") },
    { QStringLiteral("pt"), QStringLiteral("Portuguese") },
    { QStringLiteral("nl"), QStringLiteral("Dutch") },
    { QStringLiteral("pl"), QStringLiteral("Polish") },
    { QStringLiteral("ru"), QStringLiteral("Russian") },
    { QStringLiteral("uk"), QStringLiteral("Ukrainian") },
    { QStringLiteral("tr"), QStringLiteral("Turkish") },
    { QStringLiteral("ar"), QStringLiteral("Arabic") },
    { QStringLiteral("he"), QStringLiteral("Hebrew") },
    { QStringLiteral("fa"), QStringLiteral("Persian") },
    { QStringLiteral("hi"), QStringLiteral("Hindi") },
    { QStringLiteral("bn"), QStringLiteral("Bengali") },
    { QStringLiteral("ur"), QStringLiteral("Urdu") },
    { QStringLiteral("ta"), QStringLiteral("Tamil") },
    { QStringLiteral("te"), QStringLiteral("Telugu") },
    { QStringLiteral("kn"), QStringLiteral("Kannada") },
    { QStringLiteral("ml"), QStringLiteral("Malayalam") },
    { QStringLiteral("gu"), QStringLiteral("Gujarati") },
    { QStringLiteral("mr"), QStringLiteral("Marathi") },
    { QStringLiteral("pa"), QStringLiteral("Punjabi") },
    { QStringLiteral("th"), QStringLiteral("Thai") },
    { QStringLiteral("vi"), QStringLiteral("Vietnamese") },
    { QStringLiteral("id"), QStringLiteral("Indonesian") },
    { QStringLiteral("ms"), QStringLiteral("Malay") },
    { QStringLiteral("ja"), QStringLiteral("Japanese") },
    { QStringLiteral("zh"), QStringLiteral("Chinese") },
    { QStringLiteral("ko"), QStringLiteral("Korean") },
    { QStringLiteral("sv"), QStringLiteral("Swedish") },
    { QStringLiteral("da"), QStringLiteral("Danish") },
    { QStringLiteral("no"), QStringLiteral("Norwegian") },
    { QStringLiteral("fi"), QStringLiteral("Finnish") },
    { QStringLiteral("cs"), QStringLiteral("Czech") },
    { QStringLiteral("sk"), QStringLiteral("Slovak") },
    { QStringLiteral("hu"), QStringLiteral("Hungarian") },
    { QStringLiteral("ro"), QStringLiteral("Romanian") },
    { QStringLiteral("bg"), QStringLiteral("Bulgarian") },
    { QStringLiteral("el"), QStringLiteral("Greek") },
    { QStringLiteral("sr"), QStringLiteral("Serbian") },
    { QStringLiteral("hr"), QStringLiteral("Croatian") },
    { QStringLiteral("ca"), QStringLiteral("Catalan") },
    { QStringLiteral("sw"), QStringLiteral("Swahili") },
    { QStringLiteral("af"), QStringLiteral("Afrikaans") },
};

// Hotkey editing through a QKeySequenceEdit; the result is normalized
// into the "ctrl+shift+d" form the hotkey parser understands.
QString keySequenceToSpec(const QKeySequence &seq)
{
    if (seq.isEmpty()) {
        return {};
    }
    const QKeyCombination comb = seq[0];
    QStringList parts;
    if (comb.keyboardModifiers() & Qt::ControlModifier) {
        parts << QStringLiteral("ctrl");
    }
    if (comb.keyboardModifiers() & Qt::ShiftModifier) {
        parts << QStringLiteral("shift");
    }
    if (comb.keyboardModifiers() & Qt::AltModifier) {
        parts << QStringLiteral("alt");
    }
    if (comb.keyboardModifiers() & Qt::MetaModifier) {
        parts << QStringLiteral("win");
    }
    parts << QKeySequence(comb.key()).toString().toLower();
    return parts.join(QLatin1Char('+'));
}

QKeySequence specToKeySequence(const QString &spec)
{
    if (spec.trimmed().isEmpty()) {
        return {};
    }
    const QStringList parts = spec.split(QLatin1Char('+'), Qt::SkipEmptyParts);
    Qt::KeyboardModifiers mods;
    Qt::Key key = Qt::Key_unknown;
    for (const QString &part : parts) {
        if (part == QLatin1String("ctrl") || part == QLatin1String("control")) {
            mods |= Qt::ControlModifier;
        } else if (part == QLatin1String("shift")) {
            mods |= Qt::ShiftModifier;
        } else if (part == QLatin1String("alt")) {
            mods |= Qt::AltModifier;
        } else if (part == QLatin1String("win")
                   || part == QLatin1String("meta")
                   || part == QLatin1String("super")) {
            mods |= Qt::MetaModifier;
        } else {
            const QString upper = part.at(0).toUpper() + part.mid(1);
            key = static_cast<Qt::Key>(QKeySequence(upper)[0].key());
        }
    }
    if (key == Qt::Key_unknown) {
        return {};
    }
    return QKeySequence(key | mods);
}

// Builds a two-column table ("Phrase", "Text") for editing string pairs.
QTableWidget *makePairsTable(QWidget *parent)
{
    auto *table = new QTableWidget(parent);
    table->setColumnCount(2);
    table->setHorizontalHeaderLabels(
        { SettingsDialog::tr("Phrase / Word"), SettingsDialog::tr("Replacement text") });
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(0, QHeaderView::ResizeToContents);
    table->verticalHeader()->setVisible(false);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    return table;
}

void loadPairsTable(QTableWidget *table,
                    const QVector<QPair<QString, QString>> &pairs)
{
    table->setRowCount(0);
    for (const auto &pair : pairs) {
        const int row = table->rowCount();
        table->insertRow(row);
        table->setItem(row, 0, new QTableWidgetItem(pair.first));
        table->setItem(row, 1, new QTableWidgetItem(pair.second));
    }
}

void savePairsTable(QTableWidget *table,
                    QVector<QPair<QString, QString>> &pairs)
{
    pairs.clear();
    for (int row = 0; row < table->rowCount(); ++row) {
        const QString phrase = table->item(row, 0)
            ? table->item(row, 0)->text().trimmed() : QString();
        const QString text = table->item(row, 1)
            ? table->item(row, 1)->text() : QString();
        if (!phrase.isEmpty()) {
            pairs.append({ phrase, text });
        }
    }
}

void addTableRow(QTableWidget *table, const QString &phrase = {},
                 const QString &text = {})
{
    const int row = table->rowCount();
    table->insertRow(row);
    table->setItem(row, 0, new QTableWidgetItem(phrase));
    table->setItem(row, 1, new QTableWidgetItem(text));
    table->setCurrentCell(row, 0);
}

} // namespace

SettingsDialog::SettingsDialog(AppConfig *config, QWidget *parent)
    : QDialog(parent)
    , m_config(config)
    , m_accentColor(config->accentColor)
{
    setWindowTitle(QStringLiteral("Settings - Nova Dictation"));
    setAccessibleName(QStringLiteral("Settings"));
    setMinimumWidth(560);
    resize(600, 640);

    auto *tabs = new QTabWidget(this);
    tabs->setAccessibleName(QStringLiteral("Settings tabs"));

    // --- Transcription tab ---
    auto *transTab = new QWidget(this);
    auto *transForm = new QFormLayout(transTab);

    m_modelCombo = new QComboBox(transTab);
    m_modelCombo->setAccessibleName(QStringLiteral("Model"));
    for (const ModelEntry &entry : ModelCatalog::all()) {
        m_modelCombo->addItem(entry.label, entry.id);
    }

    m_languageCombo = new QComboBox(transTab);
    m_languageCombo->setAccessibleName(QStringLiteral("Language"));
    for (const auto &lang : kLanguages) {
        m_languageCombo->addItem(lang.second, lang.first);
    }

    m_deviceCombo = new QComboBox(transTab);
    m_deviceCombo->setAccessibleName(QStringLiteral("Compute device"));
    m_deviceCombo->addItem(QStringLiteral("Auto"), QStringLiteral("auto"));
    m_deviceCombo->addItem(QStringLiteral("CPU"), QStringLiteral("cpu"));
#ifdef GOONTATION_WITH_CUDA
    m_deviceCombo->addItem(QStringLiteral("CUDA"), QStringLiteral("cuda"));
#endif

    m_computeCombo = new QComboBox(transTab);
    m_computeCombo->setAccessibleName(QStringLiteral("Compute type"));
    const QStringList computeTypes = { QStringLiteral("default"),
                                       QStringLiteral("int8"),
                                       QStringLiteral("int8_float16"),
                                       QStringLiteral("float16"),
                                       QStringLiteral("float32") };
    for (const QString &t : computeTypes) {
        m_computeCombo->addItem(t, t);
    }

    m_beamSpin = new QSpinBox(transTab);
    m_beamSpin->setAccessibleName(QStringLiteral("Beam size"));
    m_beamSpin->setRange(1, 10);
    m_beamSpin->setToolTip(
        QStringLiteral("Higher values are more accurate but slower."));

    m_retriesSpin = new QSpinBox(transTab);
    m_retriesSpin->setAccessibleName(QStringLiteral("Maximum retries"));
    m_retriesSpin->setRange(1, 10);

    m_outputFormatCombo = new QComboBox(transTab);
    m_outputFormatCombo->setAccessibleName(QStringLiteral("Output format"));
    m_outputFormatCombo->addItem(QStringLiteral("Sentence case"), QStringLiteral("sentence"));
    m_outputFormatCombo->addItem(QStringLiteral("Title Case"), QStringLiteral("title"));
    m_outputFormatCombo->addItem(QStringLiteral("UPPERCASE"), QStringLiteral("upper"));
    m_outputFormatCombo->addItem(QStringLiteral("lowercase"), QStringLiteral("lower"));

    m_insertModeCombo = new QComboBox(transTab);
    m_insertModeCombo->setAccessibleName(QStringLiteral("Insert method"));
    m_insertModeCombo->addItem(QStringLiteral("Paste, fall back to typing"),
                               QStringLiteral("auto"));
    m_insertModeCombo->addItem(QStringLiteral("Paste (Ctrl+V) only"),
                               QStringLiteral("paste"));
    m_insertModeCombo->addItem(QStringLiteral("Simulated typing only"),
                               QStringLiteral("type"));

    m_maxSecondsSpin = new QSpinBox(transTab);
    m_maxSecondsSpin->setAccessibleName(QStringLiteral("Maximum recording length"));
    m_maxSecondsSpin->setRange(10, 600);
    m_maxSecondsSpin->setSuffix(QStringLiteral(" s"));

    m_translateCheck = new QCheckBox(QStringLiteral("Translate to English"),
                                     transTab);
    m_translateCheck->setToolTip(
        QStringLiteral("Transcribe in any language and insert the English "
                       "translation."));

    m_batterySaverCheck = new QCheckBox(
        QStringLiteral("Use the small model on battery power"), transTab);
    m_batterySaverCheck->setToolTip(
        QStringLiteral("On battery, transcribe with the 'tiny' model when "
                       "installed to save CPU and battery."));

    m_saveWavCheck = new QCheckBox(QStringLiteral("Save every recording as WAV"),
                                   transTab);
    m_saveWavCheck->setToolTip(
        QStringLiteral("Keep a copy of each recording for later reference."));

    auto *wavDirRow = new QWidget(transTab);
    auto *wavDirLayout = new QHBoxLayout(wavDirRow);
    wavDirLayout->setContentsMargins(0, 0, 0, 0);
    m_wavDirEdit = new QLineEdit(wavDirRow);
    m_wavDirEdit->setAccessibleName(QStringLiteral("Recording folder"));
    m_wavBrowseButton = new QPushButton(QStringLiteral("Browse..."), wavDirRow);
    wavDirLayout->addWidget(m_wavDirEdit, 1);
    wavDirLayout->addWidget(m_wavBrowseButton);

    transForm->addRow(QStringLiteral("Model"), m_modelCombo);
    transForm->addRow(QStringLiteral("Language"), m_languageCombo);
    transForm->addRow(QStringLiteral("Compute device"), m_deviceCombo);
    transForm->addRow(QStringLiteral("Compute type"), m_computeCombo);
    transForm->addRow(QStringLiteral("Beam size"), m_beamSpin);
    transForm->addRow(QStringLiteral("Max retries"), m_retriesSpin);
    transForm->addRow(QStringLiteral("Microphone"), m_micCombo = new QComboBox(transTab));
    m_micCombo->setAccessibleName(QStringLiteral("Microphone"));
    m_micCombo->addItem(QStringLiteral("System default"), QString());
    for (const QAudioDevice &dev : QMediaDevices::audioInputs()) {
        m_micCombo->addItem(dev.description(), dev.id());
    }
    transForm->addRow(QStringLiteral("Output format"), m_outputFormatCombo);
    transForm->addRow(QStringLiteral("Insert method"), m_insertModeCombo);
    transForm->addRow(QStringLiteral("Max recording length"), m_maxSecondsSpin);
    transForm->addRow(QString(), m_translateCheck);
    transForm->addRow(QString(), m_batterySaverCheck);
    transForm->addRow(QString(), m_saveWavCheck);
    transForm->addRow(QStringLiteral("Recording folder"), wavDirRow);

    // --- VAD group ---
    auto *vadGroup = new QGroupBox(QStringLiteral("Voice Activity Detection"), transTab);
    vadGroup->setAccessibleName(QStringLiteral("Voice activity detection settings"));
    auto *vadLayout = new QFormLayout(vadGroup);
    m_vadCheck = new QCheckBox(vadGroup);
    m_vadCheck->setAccessibleName(QStringLiteral("Enable voice activity detection"));
    m_vadCheck->setToolTip(
        QStringLiteral("Automatically stop recording when speech ends. "
                       "Useful for hands-free dictation."));
    vadLayout->addRow(QStringLiteral("Enable VAD"), m_vadCheck);

    m_vadThresholdSpin = new QSpinBox(vadGroup);
    m_vadThresholdSpin->setAccessibleName(QStringLiteral("VAD sensitivity threshold"));
    m_vadThresholdSpin->setRange(1, 100);
    m_vadThresholdSpin->setSuffix(QStringLiteral(" %"));
    m_vadThresholdSpin->setToolTip(
        QStringLiteral("Audio level below this percentage is treated as silence."));
    vadLayout->addRow(QStringLiteral("Silence threshold"), m_vadThresholdSpin);

    m_vadSilenceSpin = new QSpinBox(vadGroup);
    m_vadSilenceSpin->setAccessibleName(QStringLiteral("VAD silence duration"));
    m_vadSilenceSpin->setRange(100, 10000);
    m_vadSilenceSpin->setSuffix(QStringLiteral(" ms"));
    m_vadSilenceSpin->setToolTip(
        QStringLiteral("How long silence must last before auto-stopping."));
    vadLayout->addRow(QStringLiteral("Silence duration"), m_vadSilenceSpin);

    transForm->addRow(vadGroup);

    // --- Dictation mode group ---
    auto *dictationGroup = new QGroupBox(QStringLiteral("Dictation Mode"), transTab);
    dictationGroup->setAccessibleName(QStringLiteral("Dictation mode settings"));
    auto *dictationLayout = new QFormLayout(dictationGroup);

    m_continuousCheck = new QCheckBox(dictationGroup);
    m_continuousCheck->setAccessibleName(QStringLiteral("Continuous dictation mode"));
    m_continuousCheck->setToolTip(
        QStringLiteral("After each transcription, automatically start a new "
                       "recording without pressing the hotkey again."));
    dictationLayout->addRow(QStringLiteral("Continuous mode"), m_continuousCheck);

    m_punctuateCheck = new QCheckBox(dictationGroup);
    m_punctuateCheck->setAccessibleName(QStringLiteral("Punctuation and capitalization"));
    m_punctuateCheck->setToolTip(
        QStringLiteral("Use a context prompt to encourage proper punctuation "
                       "and capitalization in the transcription."));
    dictationLayout->addRow(QStringLiteral("Punctuate output"), m_punctuateCheck);

    m_textCommandsCheck = new QCheckBox(dictationGroup);
    m_textCommandsCheck->setAccessibleName(QStringLiteral("Text formatting commands"));
    m_textCommandsCheck->setToolTip(
        QStringLiteral("Process voice commands like 'new paragraph', "
                       "'period', 'comma', etc."));
    dictationLayout->addRow(QStringLiteral("Text commands"), m_textCommandsCheck);

    m_correctionCheck = new QCheckBox(dictationGroup);
    m_correctionCheck->setAccessibleName(QStringLiteral("Correction commands"));
    m_correctionCheck->setToolTip(
        QStringLiteral("Process voice commands like 'correct [word]', "
                       "'delete [word]', 'replace [word] with [new word]'."));
    dictationLayout->addRow(QStringLiteral("Correction mode"), m_correctionCheck);

    m_emojiCheck = new QCheckBox(dictationGroup);
    m_emojiCheck->setAccessibleName(QStringLiteral("Emoji commands"));
    m_emojiCheck->setToolTip(
        QStringLiteral("Say 'smiley face', 'thumbs up', 'heart', etc. to insert "
                       "the matching emoji."));
    dictationLayout->addRow(QStringLiteral("Emoji commands"), m_emojiCheck);

    m_dateTimeCheck = new QCheckBox(dictationGroup);
    m_dateTimeCheck->setAccessibleName(QStringLiteral("Date and time commands"));
    m_dateTimeCheck->setToolTip(
        QStringLiteral("Say 'insert date', 'insert time' or 'insert timestamp'."));
    dictationLayout->addRow(QStringLiteral("Date/time commands"), m_dateTimeCheck);

    m_undoCheck = new QCheckBox(dictationGroup);
    m_undoCheck->setAccessibleName(QStringLiteral("Undo commands"));
    m_undoCheck->setToolTip(
        QStringLiteral("Say 'scratch that' or 'undo last' to undo the previous "
                       "insertion (Ctrl+Z)."));
    dictationLayout->addRow(QStringLiteral("Undo commands"), m_undoCheck);

    m_fixDoubledCheck = new QCheckBox(dictationGroup);
    m_fixDoubledCheck->setAccessibleName(QStringLiteral("Fix doubled words"));
    m_fixDoubledCheck->setToolTip(
        QStringLiteral("Collapse accidental repetitions like 'the the'."));
    dictationLayout->addRow(QStringLiteral("Fix doubled words"), m_fixDoubledCheck);

    transForm->addRow(dictationGroup);

    // --- General tab ---
    auto *genTab = new QWidget(this);
    auto *genForm = new QFormLayout(genTab);

    m_hotkeyEdit = new QKeySequenceEdit(genTab);
    m_hotkeyEdit->setAccessibleName(QStringLiteral("Global hotkey"));
    m_hotkeyEdit->setToolTip(
        QStringLiteral("The shortcut that starts and stops dictation "
                       "from any application."));

    m_windowHotkeyEdit = new QKeySequenceEdit(genTab);
    m_windowHotkeyEdit->setAccessibleName(QStringLiteral("Window hotkey"));
    m_windowHotkeyEdit->setToolTip(
        QStringLiteral("The shortcut that shows or hides the Nova Dictation window."));

    m_repeatHotkeyEdit = new QKeySequenceEdit(genTab);
    m_repeatHotkeyEdit->setAccessibleName(QStringLiteral("Repeat hotkey"));
    m_repeatHotkeyEdit->setToolTip(
        QStringLiteral("Optional shortcut that repeats the last transcription. "
                       "Leave empty to disable."));

    m_notificationsCheck = new QCheckBox(
        QStringLiteral("Show completion notifications"), genTab);
    m_copyClipboardCheck = new QCheckBox(
        QStringLiteral("Also copy transcription to clipboard"), genTab);
    m_voiceFeedbackCheck = new QCheckBox(
        QStringLiteral("Screen-reader voice feedback"), genTab);
    m_voiceFeedbackCheck->setToolTip(
        QStringLiteral("Announce recording/transcription state through the "
                       "screen reader."));
    m_soundEffectsCheck = new QCheckBox(
        QStringLiteral("Play sounds on start and stop"), genTab);
    m_hideWindowCheck = new QCheckBox(
        QStringLiteral("Hide window while recording"), genTab);
    m_askQuitCheck = new QCheckBox(
        QStringLiteral("Ask before quitting"), genTab);
    m_autostartCheck = new QCheckBox(
        QStringLiteral("Start Nova Dictation when I sign in to Windows"), genTab);

    genForm->addRow(QStringLiteral("Global hotkey"), m_hotkeyEdit);
    genForm->addRow(QStringLiteral("Window hotkey"), m_windowHotkeyEdit);
    genForm->addRow(QStringLiteral("Repeat last hotkey"), m_repeatHotkeyEdit);
    genForm->addRow(QString(), m_notificationsCheck);
    genForm->addRow(QString(), m_copyClipboardCheck);
    genForm->addRow(QString(), m_voiceFeedbackCheck);
    genForm->addRow(QString(), m_soundEffectsCheck);
    genForm->addRow(QString(), m_hideWindowCheck);
    genForm->addRow(QString(), m_askQuitCheck);
    genForm->addRow(QString(), m_autostartCheck);

    // --- Appearance tab ---
    auto *appTab = new QWidget(this);
    auto *appForm = new QFormLayout(appTab);

    m_themeCombo = new QComboBox(appTab);
    m_themeCombo->setAccessibleName(QStringLiteral("Theme"));
    m_themeCombo->addItem(QStringLiteral("Dark (Catppuccin Mocha)"), QStringLiteral("dark"));
    m_themeCombo->addItem(QStringLiteral("Light (Catppuccin Latte)"), QStringLiteral("light"));
    m_themeCombo->addItem(QStringLiteral("AMOLED black"), QStringLiteral("amoled"));
    m_themeCombo->addItem(QStringLiteral("Follow system"), QStringLiteral("system"));

    m_accentButton = new QPushButton(appTab);
    m_accentButton->setAccessibleName(QStringLiteral("Accent color"));
    m_accentButton->setFixedWidth(120);

    appForm->addRow(QStringLiteral("Theme"), m_themeCombo);
    appForm->addRow(QStringLiteral("Accent color"), m_accentButton);

    auto *appHint = new QLabel(
        QStringLiteral("Theme and accent changes apply when you click OK."),
        appTab);
    appHint->setObjectName(QStringLiteral("mutedLabel"));
    appHint->setWordWrap(true);
    appForm->addRow(QString(), appHint);

    // --- Customization tab ---
    auto *custTab = new QWidget(this);
    auto *custLayout = new QVBoxLayout(custTab);

    auto *cmdLabel = new QLabel(
        QStringLiteral("Custom voice commands: say the phrase to insert the text."),
        custTab);
    cmdLabel->setObjectName(QStringLiteral("mutedLabel"));
    cmdLabel->setWordWrap(true);
    m_commandTable = makePairsTable(custTab);
    m_commandTable->setAccessibleName(QStringLiteral("Custom voice commands"));

    auto *cmdButtons = new QHBoxLayout;
    auto *cmdAdd = new QPushButton(QStringLiteral("Add"), custTab);
    auto *cmdRemove = new QPushButton(QStringLiteral("Remove"), custTab);
    cmdButtons->addWidget(cmdAdd);
    cmdButtons->addWidget(cmdRemove);
    cmdButtons->addStretch();

    auto *repLabel = new QLabel(
        QStringLiteral("Custom word replacements: words to fix automatically."),
        custTab);
    repLabel->setObjectName(QStringLiteral("mutedLabel"));
    repLabel->setWordWrap(true);
    m_replacementTable = makePairsTable(custTab);
    m_replacementTable->setAccessibleName(QStringLiteral("Custom word replacements"));

    auto *repButtons = new QHBoxLayout;
    auto *repAdd = new QPushButton(QStringLiteral("Add"), custTab);
    auto *repRemove = new QPushButton(QStringLiteral("Remove"), custTab);
    repButtons->addWidget(repAdd);
    repButtons->addWidget(repRemove);
    repButtons->addStretch();

    custLayout->addWidget(cmdLabel);
    custLayout->addWidget(m_commandTable, 3);
    custLayout->addLayout(cmdButtons);
    custLayout->addSpacing(8);
    custLayout->addWidget(repLabel);
    custLayout->addWidget(m_replacementTable, 3);
    custLayout->addLayout(repButtons);

    tabs->addTab(transTab, QStringLiteral("Transcription"));
    tabs->addTab(genTab, QStringLiteral("General"));
    tabs->addTab(appTab, QStringLiteral("Appearance"));
    tabs->addTab(custTab, QStringLiteral("Customization"));

    auto *buttons = new QDialogButtonBox(QDialogButtonBox::Ok
                                             | QDialogButtonBox::Cancel,
                                         this);

    auto *layout = new QVBoxLayout(this);
    layout->addWidget(tabs);
    layout->addWidget(buttons);

    connect(buttons, &QDialogButtonBox::accepted, this, [this]() {
        applyToConfig();
        emit hotkeyChanged(m_config->hotkey);
        emit windowHotkeyChanged(m_config->windowHotkey);
        emit repeatHotkeyChanged(m_config->repeatHotkey);
        emit configChanged();
        accept();
    });
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);

    connect(m_wavBrowseButton, &QPushButton::clicked, this, [this]() {
        const QString dir = QFileDialog::getExistingDirectory(
            this, QStringLiteral("Choose recording folder"),
            m_wavDirEdit->text().trimmed().isEmpty()
                ? AppConfig::defaultWavDir()
                : m_wavDirEdit->text());
        if (!dir.isEmpty()) {
            m_wavDirEdit->setText(dir);
        }
    });
    connect(m_accentButton, &QPushButton::clicked,
            this, &SettingsDialog::chooseAccentColor);
    connect(cmdAdd, &QPushButton::clicked, this, [this]() {
        addTableRow(m_commandTable);
    });
    connect(cmdRemove, &QPushButton::clicked, this, [this]() {
        const int row = m_commandTable->currentRow();
        if (row >= 0) {
            m_commandTable->removeRow(row);
        }
    });
    connect(repAdd, &QPushButton::clicked, this, [this]() {
        addTableRow(m_replacementTable);
    });
    connect(repRemove, &QPushButton::clicked, this, [this]() {
        const int row = m_replacementTable->currentRow();
        if (row >= 0) {
            m_replacementTable->removeRow(row);
        }
    });

    loadFromConfig();
}

void SettingsDialog::loadFromConfig()
{
    const int modelIndex = m_modelCombo->findData(m_config->model);
    if (modelIndex >= 0) {
        m_modelCombo->setCurrentIndex(modelIndex);
    }
    const int langIndex = m_languageCombo->findData(m_config->language);
    if (langIndex >= 0) {
        m_languageCombo->setCurrentIndex(langIndex);
    }
    const int deviceIndex = m_deviceCombo->findData(m_config->device);
    if (deviceIndex >= 0) {
        m_deviceCombo->setCurrentIndex(deviceIndex);
    }
    const int computeIndex = m_computeCombo->findData(m_config->computeType);
    if (computeIndex >= 0) {
        m_computeCombo->setCurrentIndex(computeIndex);
    }
    m_beamSpin->setValue(m_config->beamSize);
    m_retriesSpin->setValue(m_config->maxRetries);
    m_maxSecondsSpin->setValue(m_config->maxRecordingSeconds);
    const int fmtIndex = m_outputFormatCombo->findData(m_config->outputFormat);
    if (fmtIndex >= 0) {
        m_outputFormatCombo->setCurrentIndex(fmtIndex);
    }
    const int insertIndex = m_insertModeCombo->findData(m_config->insertMode);
    if (insertIndex >= 0) {
        m_insertModeCombo->setCurrentIndex(insertIndex);
    }
    m_translateCheck->setChecked(m_config->translateToEnglish);
    m_batterySaverCheck->setChecked(m_config->batterySaverModel);
    m_saveWavCheck->setChecked(m_config->saveRecordingsWav);
    m_wavDirEdit->setText(m_config->resolvedWavDir());
    m_hotkeyEdit->setKeySequence(specToKeySequence(m_config->hotkey));
    m_windowHotkeyEdit->setKeySequence(specToKeySequence(m_config->windowHotkey));
    m_repeatHotkeyEdit->setKeySequence(specToKeySequence(m_config->repeatHotkey));
    m_notificationsCheck->setChecked(m_config->showNotifications);
    m_copyClipboardCheck->setChecked(m_config->copyToClipboard);
    m_voiceFeedbackCheck->setChecked(m_config->voiceFeedback);
    m_soundEffectsCheck->setChecked(m_config->soundEffects);
    m_hideWindowCheck->setChecked(m_config->hideWindowWhileRecording);
    m_askQuitCheck->setChecked(m_config->askBeforeQuit);
    m_autostartCheck->setChecked(Autostart::isEnabled());

    const int themeIndex = m_themeCombo->findData(m_config->theme);
    if (themeIndex >= 0) {
        m_themeCombo->setCurrentIndex(themeIndex);
    }
    m_accentColor = m_config->accentColor;
    m_accentButton->setStyleSheet(
        QStringLiteral("background-color: %1;").arg(m_accentColor));

    // VAD settings
    m_vadCheck->setChecked(m_config->vadEnabled);
    m_vadThresholdSpin->setValue(m_config->vadThreshold);
    m_vadSilenceSpin->setValue(m_config->vadSilenceMs);

    // Dictation mode settings
    m_continuousCheck->setChecked(m_config->continuousMode);
    m_punctuateCheck->setChecked(m_config->punctuate);
    m_textCommandsCheck->setChecked(m_config->textCommands);
    m_correctionCheck->setChecked(m_config->correctionMode);
    m_emojiCheck->setChecked(m_config->emojiCommands);
    m_dateTimeCheck->setChecked(m_config->dateTimeCommands);
    m_undoCheck->setChecked(m_config->undoCommands);
    m_fixDoubledCheck->setChecked(m_config->fixDoubledWords);

    const int micIndex = m_micCombo->findData(m_config->inputDevice);
    if (micIndex >= 0) {
        m_micCombo->setCurrentIndex(micIndex);
    }

    loadPairsTable(m_commandTable, m_config->customCommands);
    loadPairsTable(m_replacementTable, m_config->customReplacements);
}

void SettingsDialog::applyToConfig()
{
    m_config->model = m_modelCombo->currentData().toString();
    m_config->language = m_languageCombo->currentData().toString();
    m_config->device = m_deviceCombo->currentData().toString();
    m_config->computeType = m_computeCombo->currentData().toString();
    m_config->beamSize = m_beamSpin->value();
    m_config->maxRetries = m_retriesSpin->value();
    m_config->inputDevice = m_micCombo->currentData().toString();
    m_config->outputFormat = m_outputFormatCombo->currentData().toString();
    m_config->insertMode = m_insertModeCombo->currentData().toString();
    m_config->maxRecordingSeconds = m_maxSecondsSpin->value();
    m_config->translateToEnglish = m_translateCheck->isChecked();
    m_config->batterySaverModel = m_batterySaverCheck->isChecked();
    m_config->saveRecordingsWav = m_saveWavCheck->isChecked();
    m_config->wavDir = m_wavDirEdit->text().trimmed();
    m_config->showNotifications = m_notificationsCheck->isChecked();
    m_config->copyToClipboard = m_copyClipboardCheck->isChecked();
    m_config->voiceFeedback = m_voiceFeedbackCheck->isChecked();
    m_config->soundEffects = m_soundEffectsCheck->isChecked();
    m_config->hideWindowWhileRecording = m_hideWindowCheck->isChecked();
    m_config->askBeforeQuit = m_askQuitCheck->isChecked();
    m_config->theme = m_themeCombo->currentData().toString();
    m_config->accentColor = m_accentColor;

    // VAD settings
    m_config->vadEnabled = m_vadCheck->isChecked();
    m_config->vadThreshold = m_vadThresholdSpin->value();
    m_config->vadSilenceMs = m_vadSilenceSpin->value();

    // Dictation mode settings
    m_config->continuousMode = m_continuousCheck->isChecked();
    m_config->punctuate = m_punctuateCheck->isChecked();
    m_config->textCommands = m_textCommandsCheck->isChecked();
    m_config->correctionMode = m_correctionCheck->isChecked();
    m_config->emojiCommands = m_emojiCheck->isChecked();
    m_config->dateTimeCommands = m_dateTimeCheck->isChecked();
    m_config->undoCommands = m_undoCheck->isChecked();
    m_config->fixDoubledWords = m_fixDoubledCheck->isChecked();

    savePairsTable(m_commandTable, m_config->customCommands);
    savePairsTable(m_replacementTable, m_config->customReplacements);

    const QString spec = keySequenceToSpec(m_hotkeyEdit->keySequence());
    if (!spec.isEmpty()) {
        m_config->hotkey = spec;
    }
    const QString windowSpec = keySequenceToSpec(m_windowHotkeyEdit->keySequence());
    if (!windowSpec.isEmpty()) {
        m_config->windowHotkey = windowSpec;
    }
    m_config->repeatHotkey = keySequenceToSpec(m_repeatHotkeyEdit->keySequence());

    // Live autostart toggle.
    const bool wantAutostart = m_autostartCheck->isChecked();
    if (wantAutostart != Autostart::isEnabled()) {
        const QString err = Autostart::setEnabled(wantAutostart);
        if (!err.isEmpty()) {
            qWarning("Autostart toggle failed: %s", qUtf8Printable(err));
        }
    }

    m_config->save();
}

void SettingsDialog::chooseAccentColor()
{
    const QColor chosen = QColorDialog::getColor(QColor(m_accentColor),
                                                 this,
                                                 QStringLiteral("Accent color"));
    if (!chosen.isValid()) {
        return;
    }
    m_accentColor = chosen.name();
    m_accentButton->setStyleSheet(
        QStringLiteral("background-color: %1;").arg(m_accentColor));
}
