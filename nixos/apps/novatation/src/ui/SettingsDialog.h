#pragma once

#include <QDialog>

class QCheckBox;
class QComboBox;
class QKeySequenceEdit;
class QLineEdit;
class QPushButton;
class QSpinBox;
class QTableWidget;
class AppConfig;

// Four-tab settings dialog (Transcription / General / Appearance /
// Customization) that edits an AppConfig in place. Accepting the dialog
// persists the config; the caller re-applies anything that needs a live
// change (hotkey, model, device, theme) via the signals.
class SettingsDialog : public QDialog
{
    Q_OBJECT
public:
    explicit SettingsDialog(AppConfig *config, QWidget *parent = nullptr);

signals:
    void hotkeyChanged(const QString &spec);
    void windowHotkeyChanged(const QString &spec);
    void repeatHotkeyChanged(const QString &spec);
    void configChanged();

private:
    void loadFromConfig();
    void applyToConfig();
    void chooseAccentColor();

    AppConfig *m_config;
    // Transcription
    QComboBox *m_modelCombo = nullptr;
    QComboBox *m_languageCombo = nullptr;
    QComboBox *m_deviceCombo = nullptr;
    QComboBox *m_computeCombo = nullptr;
    QComboBox *m_micCombo = nullptr;
    QSpinBox *m_beamSpin = nullptr;
    QSpinBox *m_retriesSpin = nullptr;
    QComboBox *m_outputFormatCombo = nullptr;
    QComboBox *m_insertModeCombo = nullptr;
    QSpinBox *m_maxSecondsSpin = nullptr;
    QCheckBox *m_translateCheck = nullptr;
    QCheckBox *m_batterySaverCheck = nullptr;
    QCheckBox *m_saveWavCheck = nullptr;
    QLineEdit *m_wavDirEdit = nullptr;
    QPushButton *m_wavBrowseButton = nullptr;
    // VAD
    QCheckBox *m_vadCheck = nullptr;
    QSpinBox *m_vadThresholdSpin = nullptr;
    QSpinBox *m_vadSilenceSpin = nullptr;
    // Dictation mode
    QCheckBox *m_continuousCheck = nullptr;
    QCheckBox *m_punctuateCheck = nullptr;
    QCheckBox *m_textCommandsCheck = nullptr;
    QCheckBox *m_correctionCheck = nullptr;
    QCheckBox *m_emojiCheck = nullptr;
    QCheckBox *m_dateTimeCheck = nullptr;
    QCheckBox *m_undoCheck = nullptr;
    QCheckBox *m_fixDoubledCheck = nullptr;
    // General
    QKeySequenceEdit *m_hotkeyEdit = nullptr;
    QKeySequenceEdit *m_windowHotkeyEdit = nullptr;
    QKeySequenceEdit *m_repeatHotkeyEdit = nullptr;
    QCheckBox *m_notificationsCheck = nullptr;
    QCheckBox *m_copyClipboardCheck = nullptr;
    QCheckBox *m_voiceFeedbackCheck = nullptr;
    QCheckBox *m_soundEffectsCheck = nullptr;
    QCheckBox *m_hideWindowCheck = nullptr;
    QCheckBox *m_askQuitCheck = nullptr;
    QCheckBox *m_autostartCheck = nullptr;
    // Appearance
    QComboBox *m_themeCombo = nullptr;
    QPushButton *m_accentButton = nullptr;
    QString m_accentColor;
    // Customization
    QTableWidget *m_commandTable = nullptr;
    QTableWidget *m_replacementTable = nullptr;
};
