#include "app/AppConfig.h"
#include "app/AppController.h"
#include "app/Logging.h"
#include "ui/Icons.h"
#include "ui/Theme.h"
#include "util/SingleInstance.h"

#include <QApplication>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("Goontation"));
    app.setApplicationDisplayName(QStringLiteral("Nova Dictation"));
    app.setApplicationVersion(QStringLiteral("1.0.0"));
    // Keep the per-user data under %APPDATA%/Goontation directly.
    app.setOrganizationName(QString());
    // Lives in the tray; windows hide rather than close.
    app.setQuitOnLastWindowClosed(false);
    app.setWindowIcon(Icons::appIcon());

#ifdef GOONTATION_CONSOLE
    const bool console = true;
#else
    const bool console = app.arguments().contains(QStringLiteral("--console"));
#endif
    Logging::setup(AppConfig::logsDir(), console);

    // A second launch activates the running instance and exits.
    SingleInstance instance;
    if (!instance.tryAcquire(QStringLiteral("Goontation"))) {
        return 0;
    }

    Theme::apply(app);

    AppController controller;
    QObject::connect(&instance, &SingleInstance::activated,
                     &controller, &AppController::showMainWindow);
    controller.start();

    return app.exec();
}
