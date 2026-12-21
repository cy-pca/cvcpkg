#!/usr/bin/env bash
# recipes/nasa-earth-imagery/build.sh: download NASA's earth and moon images, check each against its
# sha256, and stage them in share/nasa-earth-imagery with their credits.
#
# noarch (platform: any): the payload is images and text, the same everywhere. Like
# recipes/ca-bundle/build.sh it sources no per-platform helper: nothing compiles, and the only
# thing needed from the environment is the install prefix.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

OUT="${CVC_INSTALL_DIR}/share/nasa-earth-imagery"
DOC="${CVC_INSTALL_DIR}/share/doc/nasa-earth-imagery"
mkdir -p "${OUT}" "${DOC}"

EO=https://assets.science.nasa.gov/content/dam/science/esd/eo
SVS=https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a004700/a004720
GIBS=https://gibs.earthdata.nasa.gov
WMS="${GIBS}/wms/epsg4326/best/wms.cgi?SERVICE=WMS&REQUEST=GetMap&VERSION=1.3.0&LAYERS=MODIS_Aqua_Cloud_Fraction_Day&CRS=EPSG:4326&BBOX=-90,-180,90,180&WIDTH=2048&HEIGHT=1024&FORMAT=image/png"

# name  sha256  url
FILES="
world.topo.bathy.200412.3x5400x2700.jpg a9f0088972dee0254610af851c4d6838ca3f2cf79176987e0a5713e2c15ec042 ${EO}/images/bmng/bmng-topography-bathymetry/december/world.topo.bathy.200412.3x5400x2700.jpg
world.topo.200412.3x5400x2700.jpg cbdcb991150b9609652e42bd6a0ceb85c0d738491f1f6c88be825da9c534ba59 ${EO}/images/bmng/bmng-topography/december/world.topo.200412.3x5400x2700.jpg
gebco_08_rev_elev_5400x2700.jpg 97828a87bcb6549a527232455e478c5f9e4556f761b37d620a46446da17593ab ${EO}/images/bmng/topography/gebco_08_rev_elev_5400x2700.jpg
cloud_combined_2048.jpg daddaad84d7a33bbbc86cdda3f591099f57cee8607b7bcf3b67eb7e4f7a1c793 ${EO}/content-feature/bluemarble/images/cloud_combined_2048.jpg
BlackMarble_2016_01deg.jpg d87de751a264e4f8ff69c68de5dab9606daee87a6f15ae743c93200743bd7ec1 ${EO}/images/imagerecords/144000/144898/BlackMarble_2016_01deg.jpg
lroc_color_poles_2k.tif 13b797422e8c4b8607ff2b2623ac3a046a6da0132d567c2d272d92fad7052c4a ${SVS}/lroc_color_poles_2k.tif
ldem_3_8bit.jpg 6d93f887e7d8bedfe35ab89ba785e5e3ca12381bd092a5e6abe2c707dda8bb98 ${SVS}/ldem_3_8bit.jpg
MODIS_Cloud_Fraction.xml 2c6b94b2ac521a4bf5056e84d71fc37d22b71f8217d7838031c73f1c7e3c6760 ${GIBS}/colormaps/v1.3/MODIS_Cloud_Fraction.xml
MODIS_Aqua_Cloud_Fraction_Day_2026-12-16.png bbdadcbe74dbc0b7a3a3e971ecebb4c27e6c3fee8b11176bddb30d62bd9056e5 ${WMS}&TIME=2026-12-16
MODIS_Aqua_Cloud_Fraction_Day_2026-12-17.png 6a1321a5608b577c73e9fad1dfb99c79e9ab24ab8d8c868b62980a6163eeda06 ${WMS}&TIME=2026-12-17
MODIS_Aqua_Cloud_Fraction_Day_2026-12-18.png b81effe9842f58231bee0b583b7f528286138f6210e08552a9f0f537f2a6704b ${WMS}&TIME=2026-12-18
MODIS_Aqua_Cloud_Fraction_Day_2026-12-19.png b7142055741124ba2d0cb62d46d020963f8e5983fa049c4bbbcb740b894ed8d4 ${WMS}&TIME=2026-12-19
MODIS_Aqua_Cloud_Fraction_Day_2026-12-20.png 0acb9e216aa07ae349cd52bb809e28c24eecd0cfccf6e19beb05e84d106d4ad7 ${WMS}&TIME=2026-12-20
"

# sha256 of a file on stdin, whatever this host has (recipes/ca-bundle/build.sh's chain: stdin, so
# no file name, with a Windows backslash in it, can be escaped into the output).
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum <"$1" | awk '{print $1}'
  elif command -v sha256 >/dev/null 2>&1; then sha256 -q <"$1"
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 <"$1" | awk '{print $1}'
  else openssl dgst -sha256 <"$1" | awk '{print $NF}'
  fi
}

n=0
while read -r name sum url; do
  [ -n "${name}" ] || continue
  curl -fsSL --retry 5 --retry-delay 3 -o "${OUT}/${name}" "${url}"
  got=$(sha256_of "${OUT}/${name}")
  got=${got#\\}
  if [ "${got}" != "${sum}" ]; then
    echo "SHA256 mismatch for ${name}: expected ${sum}, got ${got}" >&2
    exit 1
  fi
  chmod 0644 "${OUT}/${name}"
  n=$((n + 1))
done <<<"${FILES}"
[ "${n}" -eq 13 ] || { echo "expected 13 files, staged ${n}" >&2; exit 1; }

cat >"${DOC}/NOTICE.md" <<'NOTE'
# nasa-earth-imagery: what each file is, where it comes from, and its credit

NASA's imagery is generally not subject to copyright in the United States (a work of the US
government). NASA asks to be credited and does not endorse any product that uses it. The
GEBCO-based elevation's source grid is in the public domain; GEBCO asks users to acknowledge it.

| File | What | Credit |
|---|---|---|
| world.topo.bathy.200412.3x5400x2700.jpg | Blue Marble Next Generation, December, topography and bathymetry, 5400 x 2700 | NASA Earth Observatory (Reto Stöckli, NASA Goddard Space Flight Center) |
| world.topo.200412.3x5400x2700.jpg | the same, topography only | NASA Earth Observatory (Reto Stöckli) |
| gebco_08_rev_elev_5400x2700.jpg | land elevation, 0-6400 m, 5400 x 2700 | Imagery by Jesse Allen, NASA's Earth Observatory, using data from the General Bathymetric Chart of the Oceans (GEBCO), produced by the British Oceanographic Data Centre |
| cloud_combined_2048.jpg | The Blue Marble (2002), clouds, 2048 x 1024 | NASA Goddard Space Flight Center; image by Reto Stöckli, enhancements by Robert Simmon |
| BlackMarble_2016_01deg.jpg | Black Marble 2016, colour, 3600 x 1800 | NASA Earth Observatory images by Joshua Stevens, using Suomi NPP VIIRS data from Miguel Román, NASA Goddard Space Flight Center |
| lroc_color_poles_2k.tif | the moon's colour (LRO LROC WAC), 2048 x 1024 | NASA's Scientific Visualization Studio, CGI Moon Kit (Ernie Wright), from Lunar Reconnaissance Orbiter data |
| ldem_3_8bit.jpg | the moon's elevation (LOLA), 1024 x 512 | the same |
| MODIS_Cloud_Fraction.xml | GIBS's colour map for the cloud fraction pictures (each colour's value) | NASA Global Imagery Browse Services (GIBS) |
| MODIS_Aqua_Cloud_Fraction_Day_<date>.png | MODIS on Aqua, daily cloud fraction (day), 2026-12-16 to 2026-12-20, GIBS WMS at 2048 x 1024 | Imagery from NASA's Global Imagery Browse Services (GIBS), part of NASA's Earth Science Data and Information System (ESDIS); MODIS Atmosphere, NASA Goddard Space Flight Center |

Pages: https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/ ,
https://science.nasa.gov/earth/earth-observatory/the-blue-marble-true-color-global-imagery-at-1km-resolution/ ,
https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/ , https://svs.gsfc.nasa.gov/4720 ,
https://www.earthdata.nasa.gov/engage/open-data-services-software/earthdata-developer-portal/gibs-api ,
https://www.gebco.net/data-products/gridded-bathymetry/terms-of-use .
NOTE
chmod 0644 "${DOC}/NOTICE.md"
# the use and credit terms, where cvcpkg keeps a package's licence texts
mkdir -p "${CVC_INSTALL_DIR}/share/licenses/nasa-earth-imagery"
install -m 0644 "${DOC}/NOTICE.md" "${CVC_INSTALL_DIR}/share/licenses/nasa-earth-imagery/NOTICE.md"
echo "cvcpkg: installed ${n} NASA images -> ${OUT}"
