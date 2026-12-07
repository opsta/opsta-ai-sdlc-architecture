#!/usr/bin/env bash
# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
# Before/after PNGs of the draw.io diagrams a PR or MR changes. No AI: the draw.io desktop CLI only.
#   architecture-render.sh collect   needs git and ARCH_BASE (the merge base): copies each changed
#                                    $ARCH_DIR/**/*.drawio.svg (drafts/ and archive/ excepted) as it was at ARCH_BASE
#                                    to .architecture-render/src/before/ and as it is now to .../src/after/.
#                                    Nothing changed: no src/ folder.
#   architecture-render.sh render    renders .architecture-render/src/<side>/*.drawio.svg to
#                                    .architecture-render/<side>/*.png. Uses $DRAWIO_CMD when set (inside the
#                                    draw.io image), else `docker run --network none` of the pinned $DRAWIO_IMAGE.
set -eu
dir=${ARCH_DIR:-docs/architecture}
case "${1:-}" in
  collect)
    : "${ARCH_BASE:?set ARCH_BASE to the merge base of the target branch and HEAD}"
    git diff --name-only -z "$ARCH_BASE" HEAD -- "$dir" |
      while IFS= read -r -d '' f; do
        case "$f" in *.drawio.svg) ;; *) continue ;; esac
        case "$f" in "$dir"/drafts/*|"$dir"/archive/*) continue ;; esac
        name=$(printf '%s' "${f#"$dir"/}" | tr '/' '_')
        mkdir -p .architecture-render/src/before .architecture-render/src/after
        git show "$ARCH_BASE:./$f" > ".architecture-render/src/before/$name" 2>/dev/null ||
          { rm -f ".architecture-render/src/before/$name"; echo "$f is new"; }
        if [ -f "$f" ]; then cp "$f" ".architecture-render/src/after/$name"; else echo "$f was removed"; fi
      done
    [ -d .architecture-render/src ] || echo "no diagram changed"
    ;;
  render)
    for side in before after; do
      [ -d ".architecture-render/src/$side" ] || continue
      mkdir -p ".architecture-render/$side"
      for f in ".architecture-render/src/$side"/*.drawio.svg; do
        [ -e "$f" ] || continue
        out=".architecture-render/$side/$(basename "${f%.drawio.svg}").png"
        if [ -n "${DRAWIO_CMD:-}" ]; then
          "$DRAWIO_CMD" -x -f png -o "$out" "$f" >/dev/null 2>&1 || echo "could not render $f" >&2
        else
          docker run --rm --network none -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/data:rw" -w /data \
            "$DRAWIO_IMAGE" -x -f png -o "/data/$out" "/data/$f" >/dev/null 2>&1 || echo "could not render $f" >&2
        fi
      done
      ls ".architecture-render/$side"
    done
    ;;
  *) echo "usage: $0 collect|render" >&2; exit 2 ;;
esac
