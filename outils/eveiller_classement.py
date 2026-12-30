"""Lit une fois le classement des portefeuilles, pour que sa base ne soit pas mise en pause.

Le classement de l'appli est tenu par une base Supabase en offre gratuite : sans activité pendant une semaine, Supabase la met en pause.
Le classement ne répond alors plus dans l'appli et « Quitter le classement » non plus, jusqu'à ce qu'on la rallume à la main. Une lecture par
jour suffit en général à l'éviter (Supabase ne le garantit pas) ; si la base est quand même en pause, ce robot échoue et le contrôle du jour le dit.

La demande est celle que fait l'appli sans compte, avec la clé publique livrée dans l'appli (elle ne permet que ce que les règles du serveur
autorisent). Elle ne demande qu'une date : ni pseudonyme ni performance n'est lu, et rien de la réponse n'est écrit dans le journal.
"""
import sys
import time
import urllib.error
import urllib.request

ADRESSE = 'https://jbrmyaccynjgdpoqdloe.supabase.co'
CLE_PUBLIQUE = 'sb_publishable_Q2ZNOtc3FgDC0mrANdXK_Q_8kSbcoKA'
ESSAIS = 3
PAUSE_S = 20
DELAI_S = 20


def lire(ouvrir=urllib.request.urlopen):
    """Le code de la réponse du serveur ; 0 s'il n'a pas répondu."""
    demande = urllib.request.Request(ADRESSE + '/rest/v1/classement?select=maj&limit=1', headers={'apikey': CLE_PUBLIQUE})
    try:
        with ouvrir(demande, timeout=DELAI_S) as reponse:
            return reponse.status
    except urllib.error.HTTPError as erreur:
        return erreur.code
    except (urllib.error.URLError, OSError):
        return 0


def eveiller(lire=lire, attendre=time.sleep):
    """(la base a répondu, les codes reçus) : au plus `ESSAIS` lectures, `PAUSE_S` secondes entre deux."""
    codes = []
    for essai in range(ESSAIS):
        if essai:
            attendre(PAUSE_S)
        codes.append(lire())
        if codes[-1] == 200:
            return True, codes
    return False, codes


def main(lire=lire, attendre=time.sleep):
    reussi, codes = eveiller(lire, attendre)
    if reussi:
        print('La base du classement a répondu.')
        return 0
    recus = ', '.join('pas de réponse' if c == 0 else str(c) for c in codes)
    print(f'::error::La base du classement ne répond pas ({recus}). Si Supabase l\'a mise en pause : tableau de bord Supabase, '
          'projet « appli-patrimoine. », bouton « Resume project ». Rien n\'est perdu pendant la pause.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
