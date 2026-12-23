# Third-party components

The [project license](LICENSE) covers the project source. Images, tools, operating system packages and services keep their respective licenses and terms.

- The simplified country shapes in `world-countries.json` are derived from [Natural Earth, Admin 0 countries, 1:110m](https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/). Natural Earth publishes its data in the [public domain](https://www.naturalearthdata.com/about/terms-of-use/).
- The UI uses system fonts. The telephone ringtone is synthesized at build time. The modem firmware supplies tinyalsa at runtime. The ARM build includes only the project source and generates a temporary link library.
- The [dashboard](modem-services/services/modem-ui/requirements.txt) and [voice](modem-services/services/telephone-service/requirements.txt) requirements list their Python dependencies. The Dockerfiles install system packages and optional components including ModemManager, libqmi, ALSA utilities, ADB, Zig and the optional Ookla Speedtest CLI. Review applicable terms before enabling optional software.
- [Service profiles](modem-services/docker-compose.yml) and Dockerfiles identify the upstream images and [Caddy extensions](modem-services/services/caddy/Dockerfile). Proprietary images, SDKs, firmware, credentials and production binaries are not bundled in the source tree.
- The Android build uses an operator-provided JDK and Android SDK. Private signing material belongs outside version control.
