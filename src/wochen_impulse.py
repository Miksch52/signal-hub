#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mindset- und Ruhe-Impuls der Wochenendausgabe (seit 2026-12-22).

Fester, geprüfter Vorrat ohne KI: je Kalenderwoche ein Mindset-Impuls (Dieter
Lange, Tony Robbins, Mark Minervini im Wechsel) und eine Ruheübung. Die Texte
sind sinngemäße Zusammenfassungen in eigenen Worten, keine Zitate; jede nennt
ihre Quelle. Wörtliche Minervini-Zitate leben nur in assets/minervini-zitate.js.

Regeln für neue Einträge: Quelle vorher lesen und verlinken, nichts aus dem
Gedächtnis zuschreiben, keine Kauf- oder Verkaufsempfehlung, bei Studien
Größe und Grenze nennen, keine Heilversprechen. Reine Anzeige, nie Score.
Eigene Notizen des Nutzers gehören NICHT hierher (öffentliche Datei): die liest
wochen-dossier.html nur im Browser aus privat-impulse.daten.json im Gist.
"""
from datetime import date

_NORDSTERN = ("Greator: Dieter Lange über den Nordstern", "https://greator.com/en/dieter-lange-nordstern/")
_ZUSTAND = ("Tony Robbins: Zustand unter Druck steuern",
            "https://www.tonyrobbins.com/blog/how-top-performers-master-their-state-under-pressure")
_MINDSET = ("New Trader U: Zusammenfassung von „Mindset Secrets for Winning“",
            "https://www.newtraderu.com/2023/10/21/mindset-secrets-for-winning-by-mark-minervini/")


def _m(wer, titel, kern, schritt, handel, quelle):
    return {"wer": wer, "titel": titel, "kern": kern, "schritt": schritt, "handel": handel,
            "quelle": quelle[0], "link": quelle[1]}


# Reihenfolge = Wechsel Lange, Robbins, Minervini; jede Woche der nächste.
MINDSET = [
    _m("Dieter Lange", "Erst die Haltung, dann das Verhalten",
       "Aus der Haltung folgt das Verhalten, aus dem Verhalten das Ergebnis. Wer nur am Verhalten dreht, "
       "ohne die Haltung zu ändern, kommt nach Lange nicht weit.",
       "Schreibe einen Satz auf: Mit welcher Haltung gehe ich in die neue Woche?",
       "Eine Regel hält leichter, wenn du weißt, wofür du sie hast.", _NORDSTERN),
    _m("Tony Robbins", "Der Körper geht voran",
       "Körperhaltung, Aufmerksamkeit und Sprache prägen den inneren Zustand. Am schnellsten lässt sich "
       "nach Robbins der Körper ändern: aufstehen, tief atmen, sich bewegen.",
       "Steh einmal am Tag bewusst auf, atme tief und geh zwei Minuten, bevor du etwas Wichtiges entscheidest.",
       "Vor einer Order kurz aufstehen. Die Order läuft nicht weg.", _ZUSTAND),
    _m("Mark Minervini", "Ein klares Bild vom Ziel",
       "Minervini setzt auf ein klares Bild davon, wer man werden will, und auf kleine Schritte dorthin.",
       "Beschreibe in zwei Sätzen, wie du in einem Jahr handeln willst. Wähle dann einen kleinen Schritt für diese Woche.",
       "Das Ziel beschreibt dein Vorgehen, nicht den Kontostand.", _MINDSET),
    _m("Dieter Lange", "Nicht alles, was zählt, lässt sich messen",
       "Ziele sind messbar, der Sinn dahinter oft nicht. Lange fragt deshalb zuerst nach dem persönlichen "
       "Nordstern und erst danach nach Zielen.",
       "Notiere eine Sache aus dieser Woche, die wertvoll war und in keiner Zahl steht.",
       "Ein sauber ausgelassener Trade taucht in keiner Statistik auf und war trotzdem gut.", _NORDSTERN),
    _m("Tony Robbins", "Bessere Fragen stellen",
       "Unter Druck sucht der Kopf nach dem, was schiefgeht. Robbins lenkt die Aufmerksamkeit mit Fragen um: "
       "Was läuft gut? Was habe ich in der Hand? Was kann ich lernen?",
       "Beantworte heute Abend diese drei Fragen, je ein Satz genügt.",
       "In der Hand hast du Auswahl, Größe und Stop. Den Kurs nicht.", _ZUSTAND),
    _m("Mark Minervini", "Fehler sind Lernstoff",
       "Rückschläge gehören bei Minervini zum Weg. Entscheidend ist, sie auszuwerten und daraus zu lernen.",
       "Nimm einen Fehler der letzten Wochen und schreibe auf, was du beim nächsten Mal anders machst.",
       "Ein kleiner Verlust nach Plan ist kein Fehler. Ein verschobener Stop schon.", _MINDSET),
    _m("Dieter Lange", "Enttäuschung beginnt mit einer Erwartung",
       "Lange sieht den Grund des Scheiterns weniger in den Dingen selbst als in unseren Ansprüchen an sie. "
       "Wer enttäuscht ist, hatte vorher etwas erwartet.",
       "Finde eine Erwartung, die dich gerade belastet, und formuliere sie als Wunsch um.",
       "Der Markt schuldet dir nichts. Das nimmt auch Druck.", _NORDSTERN),
    _m("Tony Robbins", "Zehn Minuten für den Tagesanfang",
       "Robbins beginnt den Tag mit einer kurzen Routine: bewusst atmen, an drei Dinge denken, für die er dankbar "
       "ist, und drei Vorhaben als gelungen vor sich sehen.",
       "Probiere es an drei Morgen, bevor du auf das Handy schaust.",
       "Erst du, dann die Kurse.",
       ("CNBC: Tony Robbins' Morgenroutine",
        "https://www.cnbc.com/2019/04/09/tony-robbins-10-minute-morning-routine-to-get-in-a-peak-state.html")),
    _m("Mark Minervini", "Verantwortung übernehmen",
       "Für Minervini liegt das Ergebnis in der eigenen Verantwortung. Ausreden kosten Kraft, Verantwortung gibt sie zurück.",
       "Ersetze einmal „Das ist passiert“ durch „Das habe ich entschieden“.",
       "Auch Nichtstun ist eine Entscheidung und darf eine gute sein.", _MINDSET),
    _m("Dieter Lange", "Ruhige Momente zählen",
       "Glück findet Lange gerade in gleichförmigen Momenten, wenn der Kopf Pause hat: ein Blick aufs Meer, "
       "ein Sonnenuntergang, ein Spaziergang.",
       "Plane am Wochenende eine halbe Stunde am Wasser, ohne Handy.",
       "Am Wochenende sind die Aktienmärkte zu. Du darfst es auch sein.",
       ("Greator: Interview mit Dieter Lange", "https://greator.com/en/dieter-lange-interview/")),
    _m("Tony Robbins", "Worte geben die Bedeutung",
       "Die Worte, mit denen wir etwas beschreiben, färben das Erlebnis. Robbins rät, aus der Katastrophe eine "
       "Rückmeldung zu machen, ohne das Problem zu leugnen.",
       "Achte einen Tag lang auf Wörter wie „immer“, „nie“ und „Katastrophe“ und ersetze sie.",
       "„Ausgestoppt“ heißt: Die Regel hat funktioniert.", _ZUSTAND),
    _m("Mark Minervini", "Dranbleiben schlägt Tempo",
       "Stetiges Lernen, Ausdauer und eine positive Haltung gehören bei Minervini zusammen.",
       "Wähle eine Gewohnheit, die fünf Minuten dauert, und halte sie sieben Tage durch.",
       "Einmal am Tag sauber prüfen bringt mehr als zehnmal nachschauen.", _MINDSET),
]


def _r(titel, dauer, symbol, schritte, wirkung, quelle, link):
    return {"titel": titel, "dauer": dauer, "symbol": symbol, "schritte": schritte,
            "wirkung": wirkung, "quelle": quelle, "link": link}


RUHE = [
    _r("Zweimal ein, lange aus", "5 Minuten", "🌬",
       ["Durch die Nase einatmen.", "Kurz nachatmen, bis die Lunge voll ist.",
        "Langsam durch den Mund ausatmen und wiederholen."],
       "In einer Stanford-Studie mit 111 Gesunden hob das tägliche Üben über einen Monat die Stimmung. "
       "Bei Schwindel aufhören.",
       "Stanford Medicine",
       "https://med.stanford.edu/news/insights/2023/02/cyclic-sighing-can-help-breathe-away-anxiety.html"),
    _r("Entspannungsfaust", "3 Minuten", "✊",
       ["Bequem hinsetzen, Hände auf die Oberschenkel.",
        "Eine Hand fünf bis zehn Sekunden zur Faust ballen, ruhig weiteratmen.",
        "Beim Ausatmen lösen, 30 Sekunden nachspüren, dann die andere Hand."],
       "Die Grundübung der Progressiven Muskelentspannung. Nicht zu fest anspannen.",
       "AOK",
       "https://www.aok.de/pk/magazin/wohlbefinden/entspannung/progressive-muskelentspannung-pmr-einfache-anleitung-client-nds/"),
    _r("Zwanzig Minuten draußen", "20 bis 30 Minuten", "🌊",
       ["Einen Ort wählen, der sich nach Natur anfühlt.", "Gehen oder sitzen, wie es passt.",
        "Handy in der Tasche lassen."],
       "In einer kleinen Studie mit 36 Teilnehmenden sank das Stresshormon Cortisol in diesem Zeitfenster am stärksten.",
       "Frontiers", "https://www.frontiersin.org/news/2019/04/09/20-minute-nature-pill-relieves-stress"),
    _r("Den Kopf auf Papier leeren", "5 Minuten", "📝",
       ["Abends Zettel und Stift nehmen.", "Aufschreiben, was in den nächsten Tagen ansteht, möglichst konkret.",
        "Zettel weglegen, Licht aus."],
       "In einer Schlafstudie mit 57 Studierenden schlief diese Gruppe schneller ein als jene, die Erledigtes notierte.",
       "Baylor University", "https://www.eurekalert.org/news-releases/538946"),
    _r("Einmal durch den Körper", "etwa 23 Minuten mit Anleitung", "🧘",
       ["Hinlegen oder bequem hinsetzen.", "Die Audio-Anleitung starten.",
        "Nichts erreichen wollen, nur wahrnehmen."],
       "Der Body Scan der Techniker Krankenkasse als kostenlose Audiodatei. "
       "Wer psychisch belastet ist, fragt vorher ärztlich nach.",
       "Techniker Krankenkasse",
       "https://www.tk.de/techniker/magazin/life-balance/aktiv-entspannen/body-scan-download-2007110"),
]


def wochen_nummer(kw):
    """„2026-KW52“ -> fortlaufende Wochenzahl. Läuft über den Jahreswechsel
    ohne Sprung weiter (KW 53 inklusive). Ungültig -> None."""
    try:
        jahr, woche = str(kw).split("-KW")
        return date.fromisocalendar(int(jahr), int(woche), 1).toordinal() // 7
    except (ValueError, TypeError):
        return None


def impulse(kw):
    """{mindset, ruhe} für diese Kalenderwoche; dieselbe KW gibt immer dasselbe."""
    n = wochen_nummer(kw)
    if n is None:
        return None
    return {"mindset": MINDSET[n % len(MINDSET)], "ruhe": RUHE[n % len(RUHE)]}
