#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="${HOME}/.local/bin"
TARGET="${BIN_DIR}/y"
SOURCE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/y.py"

usage() {
    printf 'Usage : %s [--uninstall]\n' "$0" >&2
}

if [[ "${1:-}" == "--uninstall" ]]; then
    if [[ $# -ne 1 ]]; then
        usage
        exit 2
    fi
    if [[ -L "$TARGET" ]]; then
        if [[ "$(readlink -f -- "$TARGET")" == "$(readlink -f -- "$SOURCE")" ]]; then
            rm -- "$TARGET"
            printf 'Lien supprimé : %s\n' "$TARGET"
        else
            printf 'Refus de supprimer %s : le lien pointe vers un autre fichier.\n' "$TARGET" >&2
            exit 1
        fi
    elif [[ -e "$TARGET" ]]; then
        printf 'Refus de supprimer %s : ce fichier n’est pas le lien installé par ce script.\n' "$TARGET" >&2
        exit 1
    else
        printf 'Aucune installation à supprimer dans %s.\n' "$TARGET"
    fi
    exit 0
fi

if [[ $# -ne 0 ]]; then
    usage
    exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
    printf 'Erreur : python3 est introuvable. Installe Python 3 avant de lancer Y.\n' >&2
    exit 1
fi

if [[ ! -f "$SOURCE" ]]; then
    printf 'Erreur : fichier introuvable : %s\n' "$SOURCE" >&2
    exit 1
fi

mkdir -p -- "$BIN_DIR"
if [[ -L "$TARGET" ]] && [[ "$(readlink -f -- "$TARGET")" == "$(readlink -f -- "$SOURCE")" ]]; then
    printf 'Y est déjà installé dans %s.\n' "$TARGET"
else
    ln -s -- "$SOURCE" "$TARGET"
    printf 'Y installé dans %s.\n' "$TARGET"
fi

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    printf 'Avertissement : %s n’est pas dans votre PATH.\n' "$BIN_DIR" >&2
    printf 'Ajoutez ce dossier à votre PATH pour lancer Y avec la commande « y ».\n' >&2
fi
