#pragma once

#include <QString>

// Audio feedback for dictation events. Plays a short sound cue when
// recording starts, stops, or transcription completes. On Windows this
// uses PlaySound with system sounds; on other platforms it falls back
// to QApplication::beep(). All functions are no-ops if sound is disabled.
namespace SoundEffect {

// Play a sound when recording starts.
void playRecordStart();

// Play a sound when recording stops.
void playRecordStop();

// Play a sound when transcription completes.
void playTranscriptionComplete();

// Play a sound for an error.
void playError();

// Enable or disable sound effects.
void setEnabled(bool enabled);
bool isEnabled();

} // namespace SoundEffect
