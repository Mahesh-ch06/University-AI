export function embedImages(html: string, images: Record<string, string>) {
  return html.replace(/src="(cid:[^"]+)"/g, (whole, ref) =>
    images[ref] ? 'src="' + images[ref] + '"' : whole,
  );
}
