#!/bin/sh
# NASA Blue Marble (topography + bathymetry, Jan 2004) and Black Marble 2016. See Documentation/ASSET_LICENSES.md.
set -e
cd "$(dirname "$0")/.."; mkdir -p build/dl; cd build/dl
B=https://assets.science.nasa.gov/content/dam/science/esd/eo/images
curl -fSLO "$B/bmng/bmng-topography-bathymetry/january/world.topo.bathy.200401.3x21600x10800.jpg"
curl -fSLO "$B/imagerecords/144000/144898/BlackMarble_2016_3km.jpg"
