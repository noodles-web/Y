# Y

[![CI](https://github.com/noodles-web/Y/actions/workflows/ci.yml/badge.svg)](https://github.com/noodles-web/Y/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-green.svg)](LICENSE)
[![Python 3](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)

Y est un centre de contrôle minimaliste pour le terminal Linux, avec monitoring, contrôles système et jeux.  
Il tient dans un seul fichier Python 3 et ne nécessite aucune dépendance Python.

Environnement testé : Nobara 43, KDE et Konsole.

<img width="1920" height="1080" alt="Screenshot_20261220_000358" src="https://github.com/user-attachments/assets/3d7be848-1458-4b29-8a80-ca3cf32bbf60" />
 Vidéo de présentation : https://youtu.be/181liWoPZSg

## Fonctionnalités

Y propose 18 vues : Aperçu, CPU, Mémoire, Stockage, Réseau, GPU, Processus, Système, Contrôle, Historique, Gaming, Conteneurs, Ports, Journal, Mises à jour, Focus, Snake et 2048.

- **Processus :** sélection avec ↑↓, terminaison avec `k` et confirmation, tri CPU/mémoire avec `s`.
- **Contrôle :** profil d’énergie, volume, luminosité, Wi-Fi et Bluetooth; ↑↓ pour choisir, `+` / `-` pour régler, espace pour basculer. État de santé de la batterie.
- **Historique :** courbes CPU, RAM, température et réseau sur 10 minutes.
- **Gaming :** jeu Steam en cours, GPU, VRAM, GameMode, Vulkan et bibliothèque Steam.
- **Conteneurs :** Docker, Podman et libvirt.
- **Focus :** Pomodoro et notes rapides.
- **Alertes :** bannière et notification de bureau pour la température, la RAM, le disque et la batterie; seuils réglables.
- **Thèmes :** azur, nord, gruvbox, graphite et clair.

## Installation

```bash
git clone https://github.com/noodles-web/Y.git
cd Y
./install.sh
```

Le programme est installé sous `~/.local/bin/y`. Si nécessaire, ajoute `~/.local/bin` à ton `PATH`.

Pour désinstaller le lien créé par le script :

```bash
./install.sh --uninstall
```

## Utilisation

Lance Y dans un terminal :

```bash
y
```

| Touche | Action |
| --- | --- |
| `1` à `9`, `Tab`, `←` / `→` | Changer de vue |
| `/` | Ouvrir la palette de commandes |
| `t` | Changer de thème |
| `g` | Aller à Snake |
| `q` | Quitter |

Dans la vue Processus, `↑` / `↓` sélectionnent un processus, `k` demande confirmation avant de le terminer et `s` change le tri entre CPU et mémoire.

### Palette de commandes

La palette accepte `theme`, `kill`, `profil`, `vol`, `lum`, `wifi`, `bt`, `note`, `seuil`, `aide` ou le nom d’une vue.

### Options en ligne de commande

| Option | Résultat |
| --- | --- |
| `y --once` | Affiche un rapport texte |
| `y --json` | Affiche un instantané JSON |
| `y --selftest` | Teste toutes les vues |

## Outils optionnels

Ces outils activent des informations ou contrôles supplémentaires. Les vues correspondantes indiquent « indisponible » lorsqu’un outil manque : `wpctl`, `brightnessctl`, `powerprofilesctl`, `nmcli`, `bluetoothctl`, `nvidia-smi`, `vulkaninfo`, `gamemoded`, `docker`, `podman`, `virsh` et `notify-send`.

## Configuration

La configuration utilisateur est enregistrée dans `~/.config/y/` : `config.json`, `notes.txt` et les records des jeux.

## Licence

Y est distribué sous licence MIT. Voir [LICENSE](LICENSE).
