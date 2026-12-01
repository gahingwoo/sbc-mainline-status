#!/bin/sh
# Assemble web/patternfly/patternfly-site.css from the parts of
# @patternfly/patternfly this site uses, so pages do not ship the full bundle.
# Needs node and npm; nothing else does. Run from the repo root:
#
#   sh tools/patternfly/build.sh
#
# The output is committed, so the site build itself is Python only.
# Same approach as mabc-ws and gahingwoo.com.
set -e

COMPONENTS="Page/page Masthead/masthead Button/button Card/card Backdrop/backdrop \
            Nav/nav SkipToContent/skip-to-content JumpLinks/jump-links \
            Content/content Title/title DescriptionList/description-list \
            Table/table Table/table-grid Table/table-scrollable \
            Toolbar/toolbar TextInputGroup/text-input-group FormControl/form-control \
            EmptyState/empty-state Badge/badge AboutModalBox/about-modal-box BackToTop/back-to-top Label/label Label/label-group Wizard/wizard Radio/radio Check/check Form/form ActionList/action-list ModalBox/modal-box Menu/menu ToggleGroup/toggle-group InputGroup/input-group MenuToggle/menu-toggle"
LAYOUTS="Stack/stack Flex/flex Grid/grid Bullseye/bullseye"

OUT=web/patternfly
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

( cd "$WORK" && npm pack @patternfly/patternfly@6 >/dev/null 2>&1 && tar xzf patternfly-patternfly-*.tgz )
PKG="$WORK/package"
mkdir -p "$OUT"

{
  echo "/* Built by tools/patternfly/build.sh from @patternfly/patternfly $(node -p "require('$PKG/package.json').version"). Do not edit. */"
  cat "$PKG/patternfly-base.css"
  for c in $COMPONENTS; do cat "$PKG/components/$c.css"; done
  for l in $LAYOUTS; do cat "$PKG/layouts/$l.css"; done
} > "$OUT/patternfly-site.css"

# PatternFly's @font-face rules resolve relative to the stylesheet.
for d in RedHatDisplay RedHatText RedHatMono; do
  mkdir -p "$OUT/assets/fonts/$d"
  cp "$PKG/assets/fonts/$d/"*VF.woff2 "$PKG/assets/fonts/$d/"*VF-Italic.woff2 "$OUT/assets/fonts/$d/"
done

# The about modal's background artwork, addressed from inside the stylesheet.
mkdir -p "$OUT/assets/images"
cp "$PKG/assets/images/pf-background.svg" "$OUT/assets/images/"

node -p "'@patternfly/patternfly ' + require('$PKG/package.json').version" > "$OUT/VERSION"
echo "components: $COMPONENTS" >> "$OUT/VERSION"
echo "layouts: $LAYOUTS" >> "$OUT/VERSION"

wc -c "$OUT/patternfly-site.css"
