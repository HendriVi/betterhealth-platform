import { useEffect, useState } from "react";
import { Button, Dialog } from "./components";

type InstallPrompt = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};
const text = {
  en: {
    open: "Use as app",
    title: "BetterHealth on your device",
    close: "Close installation instructions",
    intro:
      "Add BetterHealth to your Home Screen or desktop to open it in its own app window.",
    install: "Install BetterHealth",
    iphone: "iPhone / iPad",
    iphoneSteps:
      "Open this address in Safari. Choose Share → Add to Home Screen → Add. Enable ‘Open as Web App’ if offered.",
    desktop: "Windows / Android",
    desktopSteps:
      "Open this address in Edge or Chrome. Use the install icon in the address bar, or the browser menu → Apps / Install app / Add to Home screen. The exact menu name varies by browser.",
    connection:
      "An internet or private network connection to the running BetterHealth server is required. Keep your laptop and Docker Desktop running for this local trial.",
    local:
      "This localhost address works only on this laptop. Your phone needs the private HTTPS address configured for this installation; opening 127.0.0.1 on your phone will not reach your laptop.",
    privacy:
      "Health records remain on the server. This app does not cache records for offline use or queue changes while disconnected.",
    installed: "BetterHealth is installed on this device.",
    unavailable:
      "Installation was not completed. You can use the browser menu instead.",
    offline:
      "Connection unavailable. Changes cannot be saved until the connection returns. Keep this page open to retain entries you have not saved.",
  },
  de: {
    open: "Als App verwenden",
    title: "BetterHealth auf Ihrem Gerät",
    close: "Installationshinweise schliessen",
    intro:
      "Fügen Sie BetterHealth zum Home-Bildschirm oder Desktop hinzu, um es in einem eigenen App-Fenster zu öffnen.",
    install: "BetterHealth installieren",
    iphone: "iPhone / iPad",
    iphoneSteps:
      "Öffnen Sie diese Adresse in Safari. Wählen Sie Teilen → Zum Home-Bildschirm → Hinzufügen. Aktivieren Sie ‘Als Web-App öffnen’, falls diese Option angezeigt wird.",
    desktop: "Windows / Android",
    desktopSteps:
      "Öffnen Sie diese Adresse in Edge oder Chrome. Verwenden Sie das Installationssymbol in der Adressleiste oder das Browsermenü → Apps / App installieren / Zum Startbildschirm hinzufügen. Die genaue Bezeichnung hängt vom Browser ab.",
    connection:
      "Eine Internet- oder private Netzwerkverbindung zum laufenden BetterHealth-Server ist erforderlich. Lassen Sie für diesen lokalen Test den Laptop und Docker Desktop eingeschaltet.",
    local:
      "Diese lokale Adresse funktioniert nur auf diesem Laptop. Ihr Telefon benötigt die für diese Installation eingerichtete private HTTPS-Adresse. 127.0.0.1 auf dem Telefon führt nicht zu Ihrem Laptop.",
    privacy:
      "Gesundheitsdaten bleiben auf dem Server. Die App speichert keine Gesundheitsdaten für die Offline-Nutzung und stellt Änderungen bei fehlender Verbindung nicht in eine Warteschlange.",
    installed: "BetterHealth ist auf diesem Gerät installiert.",
    unavailable:
      "Die Installation wurde nicht abgeschlossen. Sie können stattdessen das Browsermenü verwenden.",
    offline:
      "Keine Verbindung. Änderungen können erst nach Wiederherstellung der Verbindung gespeichert werden. Lassen Sie diese Seite geöffnet, damit ungespeicherte Eingaben erhalten bleiben.",
  },
};
export function NetworkStatus({ locale }: { locale: string }) {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  const language = locale === "de" ? "de" : "en";
  return online ? null : (
    <p className="network-status" role="status" lang={language}>
      {text[language].offline}
    </p>
  );
}
export default function InstallApp({ locale }: { locale: string }) {
  const [open, setOpen] = useState(false),
    [prompt, setPrompt] = useState<InstallPrompt | null>(null);
  const [message, setMessage] = useState(""),
    [installed, setInstalled] = useState(false);
  const language = locale === "de" ? "de" : "en",
    copy = text[language];
  useEffect(() => {
    const display = window.matchMedia("(display-mode: standalone)");
    const update = () =>
      setInstalled(
        display.matches ||
          Boolean(
            (navigator as Navigator & { standalone?: boolean }).standalone,
          ),
      );
    const available = (event: Event) => {
      event.preventDefault();
      setPrompt(event as InstallPrompt);
    };
    const completed = () => {
      setInstalled(true);
      setPrompt(null);
    };
    update();
    window.addEventListener("beforeinstallprompt", available);
    window.addEventListener("appinstalled", completed);
    display.addEventListener("change", update);
    return () => {
      window.removeEventListener("beforeinstallprompt", available);
      window.removeEventListener("appinstalled", completed);
      display.removeEventListener("change", update);
    };
  }, []);
  return (
    <>
      <button
        className="text-button"
        lang={language}
        onClick={() => setOpen(true)}
      >
        {copy.open}
      </button>
      {open && (
        <Dialog
          title={copy.title}
          close={() => setOpen(false)}
          language={language}
          closeLabel={copy.close}
        >
          <div className="install-instructions">
            <p>{copy.intro}</p>
            {installed ? (
              <p role="status">{copy.installed}</p>
            ) : (
              prompt && (
                <Button
                  onClick={() =>
                    void (async () => {
                      const current = prompt;
                      setPrompt(null);
                      setMessage("");
                      try {
                        await current.prompt();
                        await current.userChoice;
                      } catch {
                        setMessage(copy.unavailable);
                      }
                    })()
                  }
                >
                  {copy.install}
                </Button>
              )
            )}
            {message && <p role="status">{message}</p>}
            <h3>{copy.iphone}</h3>
            <p>{copy.iphoneSteps}</p>
            <h3>{copy.desktop}</h3>
            <p>{copy.desktopSteps}</p>
            {["localhost", "127.0.0.1", "[::1]"].includes(
              location.hostname,
            ) && <p className="install-local-note">{copy.local}</p>}
            <p>{copy.connection}</p>
            <p className="fine">{copy.privacy}</p>
          </div>
        </Dialog>
      )}
    </>
  );
}
