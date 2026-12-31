# Pi Modem · Linux 7.3.10wifi-rt

Raspberry Pi 5 · ARM64 · 16 KiB · PREEMPT_RT · [English](#english) · [Italiano](#italiano)

[pi-modem-7.3.10wifi-rt-source.tar](https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/pi-modem-7.3.10wifi-rt-source.tar) · [pi-modem-7.3.10wifi-rt-arm64.tar.gz](https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/pi-modem-7.3.10wifi-rt-arm64.tar.gz) · [SHA256SUMS](https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/SHA256SUMS)

| Component / Componente | Reference / Riferimento |
| --- | --- |
| [Raspberry Pi Linux](https://github.com/raspberrypi/linux/commit/5dbeae9b75e164c5a5a7f29072b3c2fd1a8cebd6) | `5dbeae9b75e164c5a5a7f29072b3c2fd1a8cebd6` |
| Git tree with patch / Albero Git con patch | `19d6916a7c6752b8428dcb16889b9bef10a992e0` |
| Local change / Modifica locale (2026-12-27) | `vl805-pi5.patch` → `drivers/usb/host/xhci-pci.c` |
| SHA-256 · `linux-7.3.10wifi-rt.tar.gz` | `b4c99e0bd0ee1b659da7e702b929873ccd97a48eed66984a854fd761b2b3dcab` |
| SHA-256 · `kernel_2712_rt.img` | `a4b43726477d2a8096c930fd86e7b50747bdc684b7f72178044c282232a5cbe4` |
| Modules / Moduli | 1854 · `lib/modules/7.3.10wifi-rt/` |
| Compiler / Compilatore | `aarch64-linux-gnu-gcc` Debian 14.2.0-19 · GNU ld 2.44 |

## English

For the VL805 USB controller on PCIe, keep the 40-bit DMA mask. The final assignment previously reduced it to 36 bits.

### Get the source

Use the **-source.tar** asset in the [kernel release](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt). It includes the complete patched Linux tree inside `linux-7.3.10wifi-rt.tar.gz`, plus the exact `config-rt`, patch and Bash build script. Extract the inner archive to browse it directly. The patch documents the difference from upstream and is already applied. The automatic GitHub zip and tar.gz links contain the project checkout. In a checkout, go to `hardware/kernel` and skip the download commands below. The script downloads and verifies the Linux archive on first use.

On Debian 13 ARM64 install the prerequisites. For an amd64 build host also install `crossbuild-essential-arm64`. Keep the prefixed compiler name even on ARM64. Toolchain changes can alter the configuration or binary.

```bash
sudo apt install build-essential bc flex bison libelf-dev libssl-dev kmod cpio xz-utils zstd rsync python3 file device-tree-compiler ca-certificates curl
```

From an empty directory, download the source bundle once. After extracting it you can build offline with the dependencies installed.

```bash
curl -fLO https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/SHA256SUMS
curl -fLO https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/pi-modem-7.3.10wifi-rt-source.tar
grep -F '  pi-modem-7.3.10wifi-rt-source.tar' SHA256SUMS | sha256sum --check - &&
    tar -xf pi-modem-7.3.10wifi-rt-source.tar &&
    cd pi-modem-7.3.10wifi-rt-source
```

### Build

Run as a regular Linux user in the extracted folder or the checkout's `hardware/kernel` directory. For a configuration-only test, use `WORKDIR="$PWD/test-config" bash build.sh --prepare`. Each build requires a new work directory with no spaces. The script checks checksums, runs `olddefconfig`, compares the full configuration and checks the version suffix. Optional pahole detection is disabled for this build without BTF.

```bash
bash build.sh --check && JOBS=2 bash build.sh
```

Find the image and matching modules under `out-7.3.10wifi-rt/stage/`. The full build checks module count and dependencies. For the prebuilt **-arm64.tar.gz** package, verify its line in SHA256SUMS and extract into an empty staging directory. With both packages in one folder, use `sha256sum --check SHA256SUMS`.

### Boot on a test system

Build and verification leave the host untouched. Use a spare boot medium and keep a working fallback. Install the matching module directory on the target, run `sudo depmod -a 7.3.10wifi-rt` there and build **your own** initramfs for that release, for example with `sudo mkinitramfs -o /boot/firmware/initramfs_2712_rt 7.3.10wifi-rt` on Debian with initramfs-tools. Check storage and network drivers. Use the image from `boot/` and the supplied Pi 5 DTB in the firmware partition. Review the [boot example](#boot) for the applicable Pi 5 section and remove conflicting selectors on the test medium. Preserve your firmware, overlays and network settings. Verify `uname -r`, module loading and network access after boot. Restore the previous boot selections and matching files if any check fails.

## Italiano

Per il controller USB VL805 su PCIe viene mantenuta la maschera DMA a 40 bit. Una seconda assegnazione la riduceva a 36 bit.

### Scaricare i sorgenti

Scegli il file **-source.tar** nella [release del kernel](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt). Contiene i sorgenti Linux completi in `linux-7.3.10wifi-rt.tar.gz`, la configurazione originale `config-rt`, la patch e lo script Bash. Per leggere il codice puoi estrarre anche l’archivio interno. La patch è già applicata. Gli archivi automatici zip e tar.gz di GitHub contengono il progetto. Se hai clonato il repository entra in `hardware/kernel` e salta i comandi di download. Al primo avvio lo script scarica e verifica i sorgenti Linux.

Su Debian 13 ARM64 installa le dipendenze. Su amd64 aggiungi `crossbuild-essential-arm64`. Mantieni il nome del compilatore con prefisso anche su ARM64. Versioni diverse degli strumenti possono cambiare la configurazione o il binario.

```bash
sudo apt install build-essential bc flex bison libelf-dev libssl-dev kmod cpio xz-utils zstd rsync python3 file device-tree-compiler ca-certificates curl
```

Per scaricare una volta sola il pacchetto completo parti da una cartella vuota. Con le dipendenze installate potrai poi compilare anche senza Internet.

```bash
curl -fLO https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/SHA256SUMS
curl -fLO https://github.com/citroale90/pi-modem/releases/download/kernel-7.3.10wifi-rt/pi-modem-7.3.10wifi-rt-source.tar
grep -F '  pi-modem-7.3.10wifi-rt-source.tar' SHA256SUMS | sha256sum --check - &&
    tar -xf pi-modem-7.3.10wifi-rt-source.tar &&
    cd pi-modem-7.3.10wifi-rt-source
```

### Compilare

Usa un utente Linux ordinario nella cartella estratta o in `hardware/kernel` del repository. Per provare solo la configurazione esegui `WORKDIR="$PWD/test-config" bash build.sh --prepare`. Ogni compilazione richiede una nuova cartella di lavoro senza spazi. Lo script verifica le impronte, esegue `olddefconfig`, confronta tutta la configurazione e verifica il suffisso della versione. La ricerca di pahole è disattivata per questa compilazione senza BTF.

```bash
bash build.sh --check && JOBS=2 bash build.sh
```

Trovi immagine e moduli in `out-7.3.10wifi-rt/stage/`. La compilazione completa controlla numero e dipendenze dei moduli. Se usi il pacchetto precompilato **-arm64.tar.gz**, verifica la sua riga in SHA256SUMS ed estrailo in una cartella vuota. Con entrambi gli archivi nella stessa cartella basta `sha256sum --check SHA256SUMS`.

### Avviare su un sistema di prova

Lo script non installa nulla sul sistema. Usa un supporto di prova e conserva un avvio funzionante. Copia la directory dei moduli corrispondente sul sistema di destinazione ed esegui lì `sudo depmod -a 7.3.10wifi-rt`. Genera **il tuo initramfs** per questa versione, ad esempio con `sudo mkinitramfs -o /boot/firmware/initramfs_2712_rt 7.3.10wifi-rt` su Debian con initramfs-tools. Verifica i driver del disco e della rete. Usa nella partizione firmware l’immagine in `boot/` e il DTB per Pi 5 fornito. Adatta l’[esempio di avvio](#boot) alla sezione Pi 5 eliminando eventuali selettori in conflitto sul supporto di prova. Conserva firmware, overlay e impostazioni di rete. Dopo l’avvio verifica `uname -r`, moduli e connettività. In caso di problemi ripristina le precedenti scelte di avvio e i relativi file.

## Boot

`config.txt` · Raspberry Pi 5 · `initramfs_2712_rt`

```ini
auto_initramfs=1
kernel=kernel_2712_rt.img
device_tree=bcm2712-rpi-5-b-rt.dtb
```

## Licenses / Licenze

Linux · GPL-2.0 WITH Linux-syscall-note · see / vedi `COPYING` and `LICENSES/` in the Linux source archive / nell’archivio dei sorgenti Linux. Build script · GPL-2.0-only.
