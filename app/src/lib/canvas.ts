import { useLayoutEffect, useState, type RefObject } from "react";

export type Size = { width: number; height: number };

/**
 * An element's size in whole pixels, as it changes. It is measured before the browser paints, or what is drawn to fit
 * it is missing for a frame as it opens.
 */
export function useSize(element: RefObject<HTMLElement | null>): Size {
  const [size, setSize] = useState<Size>({ width: 0, height: 0 });

  useLayoutEffect(() => {
    const measured = element.current!;
    const measure = () => {
      const { width, height } = measured.getBoundingClientRect();
      const nextWidth = Math.floor(width);
      const nextHeight = Math.floor(height);
      setSize((before) =>
        before.width === nextWidth && before.height === nextHeight
          ? before
          : { width: nextWidth, height: nextHeight },
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(measured);
    return () => observer.disconnect();
  }, [element]);

  return size;
}

/** Clear a canvas and fit it to `size` at the screen's own density, to draw on in CSS pixels. */
export function blankContext(
  canvas: HTMLCanvasElement,
  size: Size,
): CanvasRenderingContext2D {
  const context = canvas.getContext("2d")!;
  const scale = window.devicePixelRatio;
  const pixelWidth = Math.round(size.width * scale);
  const pixelHeight = Math.round(size.height * scale);
  // Only resize the backing buffer when dimensions change; reassigning width/height reallocates the GPU surface.
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
    context.setTransform(scale, 0, 0, scale, 0, 0);
  } else {
    context.setTransform(scale, 0, 0, scale, 0, 0);
    context.clearRect(0, 0, size.width, size.height);
  }
  return context;
}
