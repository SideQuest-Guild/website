// A dungeon guide's floor maps open huge in one shared dialog: a copy of the map you clicked, sized to fill the
// screen's height, with − and + to zoom further and the screen to scroll around it. The copy keeps its stop links,
// so a mark still jumps to that stop's notes (closing the dialog on the way).

/** Biggest zoom past the fitted size; past this the parchment is just blur. */
const MAX_ZOOM = 4;

export function setupMapExpand(
  dialog: HTMLDialogElement,
  signal: AbortSignal,
): {
  open: (map: HTMLElement, focusHref?: string) => void;
} {
  const body = dialog.querySelector<HTMLElement>("[data-map-body]")!;
  const title = dialog.querySelector<HTMLElement>("[data-map-title-slot]")!;
  const zoomOut = dialog.querySelector<HTMLButtonElement>("[data-map-zoom-out]")!;
  const zoomIn = dialog.querySelector<HTMLButtonElement>("[data-map-zoom-in]")!;
  let copy: HTMLElement | undefined;
  let aspect = 1;
  let zoom = 1;
  let copies = 0;

  /** The room the dialog gives the map, inside its padding. */
  const room = (): { width: number; height: number } => {
    const pad = parseFloat(getComputedStyle(body).paddingLeft) * 2;
    return { width: body.clientWidth - pad, height: body.clientHeight - pad };
  };
  /** The map's width when all of it fits the dialog. */
  const fitted = (): number => Math.min(room().width, room().height * aspect);

  /** Resizes the copy to the current zoom, keeping the point at the middle of the screen where it was. */
  const resize = (): void => {
    if (!copy) {
      return;
    }
    const midX = (body.scrollLeft + body.clientWidth / 2) / body.scrollWidth;
    const midY = (body.scrollTop + body.clientHeight / 2) / body.scrollHeight;
    copy.style.width = `${Math.round(fitted() * zoom)}px`;
    // Marks and lines are drawn in map pixels: keep them the size they are on a map shown at its own size, however
    // far it's zoomed, so zooming spreads close stops apart instead of growing them into each other.
    const sheet = copy.querySelector(".floor-plate")!.getBoundingClientRect().width;
    const native = copy.querySelector("svg")!.viewBox.baseVal.width;
    copy.style.setProperty("--ink", Math.min(1, native / sheet).toFixed(4));
    body.scrollLeft = midX * body.scrollWidth - body.clientWidth / 2;
    body.scrollTop = midY * body.scrollHeight - body.clientHeight / 2;
    zoomOut.disabled = zoom <= 1;
    zoomIn.disabled = zoom >= MAX_ZOOM;
  };

  const open = (map: HTMLElement, focusHref?: string): void => {
    copy = map.cloneNode(true) as HTMLElement;
    copy.classList.remove("can-expand");
    copy.querySelector("[data-map-expand]")?.remove();
    // The copy's ids (the arrowhead marker) must not clash with the original's, or its lines lose their arrows.
    const suffix = `-big${++copies}`;
    for (const element of copy.querySelectorAll("[id]")) {
      const id = element.id;
      element.id = id + suffix;
      for (const user of copy.querySelectorAll(`[marker-mid="url(#${id})"], [marker-end="url(#${id})"]`)) {
        for (const attr of ["marker-mid", "marker-end"]) {
          if (user.getAttribute(attr) === `url(#${id})`) {
            user.setAttribute(attr, `url(#${element.id})`);
          }
        }
      }
    }
    // The page's copy picks its image for a column; this one is the full screen, so take the sharpest.
    for (const source of copy.querySelectorAll<HTMLSourceElement | HTMLImageElement>("source, img")) {
      source.sizes = "100vw";
    }
    copy.querySelector("img")?.setAttribute("loading", "eager");
    aspect = Number(map.dataset.aspect) || 1.5;
    title.textContent = map.dataset.mapTitle ?? "Map";
    body.replaceChildren(copy);
    dialog.showModal();
    // A tall phone gets the map at its full height, to scroll sideways; a stop opened from its notes starts zoomed
    // in on that stop, ringed.
    const fill = Math.min((room().height * aspect) / fitted(), MAX_ZOOM);
    zoom = Math.max(Math.round(fill * 2) / 2, focusHref ? 2 : 1);
    resize();
    const mark = focusHref ? copy.querySelector<HTMLElement>(`.route-hit[href="${focusHref}"]`) : null;
    if (mark) {
      mark.classList.add("is-focus");
      const box = body.getBoundingClientRect();
      const at = mark.getBoundingClientRect();
      body.scrollLeft += at.left + at.width / 2 - (box.left + box.width / 2);
      body.scrollTop += at.top + at.height / 2 - (box.top + box.height / 2);
    } else {
      body.scrollLeft = (body.scrollWidth - body.clientWidth) / 2;
      body.scrollTop = (body.scrollHeight - body.clientHeight) / 2;
    }
  };

  const step = (by: number): void => {
    zoom = Math.min(Math.max(zoom + by, 1), MAX_ZOOM);
    resize();
  };
  zoomOut.addEventListener("click", () => step(-1), { signal });
  zoomIn.addEventListener("click", () => step(1), { signal });
  dialog.querySelector("[data-map-close]")!.addEventListener("click", () => dialog.close(), { signal });
  dialog.addEventListener(
    "click",
    (event) => {
      const target = event.target as Element;
      // A stop mark navigates to its notes, so the dialog gets out of the way first; the bare dark around the map
      // closes it like a backdrop.
      if (target.closest(".route-hit") || target === body || target === dialog) {
        dialog.close();
      }
    },
    { signal },
  );
  dialog.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "+" || event.key === "=") {
        step(1);
      } else if (event.key === "-" || event.key === "_") {
        step(-1);
      }
    },
    { signal },
  );
  dialog.addEventListener(
    "close",
    () => {
      body.replaceChildren();
      copy = undefined;
    },
    { signal },
  );
  window.addEventListener("resize", resize, { signal });

  // Every whole-floor map opens from its corner button or a click anywhere on it but a stop mark.
  for (const map of document.querySelectorAll<HTMLElement>("[data-map-title]")) {
    const button = map.querySelector<HTMLButtonElement>("[data-map-expand]");
    if (!button) {
      continue;
    }
    button.hidden = false;
    map.classList.add("can-expand");
    button.addEventListener("click", () => open(map), { signal });
    map.querySelector(".floor-plate")!.addEventListener(
      "click",
      (event) => {
        if (!(event.target as Element).closest(".route-hit")) {
          open(map);
        }
      },
      { signal },
    );
  }

  return { open };
}
