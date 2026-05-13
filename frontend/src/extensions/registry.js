/**
 * Frontend extension registry.
 *
 * Extensions register UI components here.
 * The registry matches a file's MIME type against each extension's `handles`
 * patterns to find the right viewer component.
 *
 * To add a new viewer:
 *   1. Create src/extensions/MyViewer.jsx
 *   2. Call registry.register({ name, handles, component }) at the bottom of that file
 */

const extensions = []

export const registry = {
  register(ext) {
    extensions.push(ext)
  },

  /** Find the first extension that handles the given MIME type. */
  resolve(mimeType) {
    if (!mimeType) return null
    return extensions.find((ext) =>
      ext.handles.some((pattern) => {
        if (pattern.endsWith('/*')) {
          return mimeType.startsWith(pattern.slice(0, -1))
        }
        return mimeType === pattern
      }),
    ) ?? null
  },

  all() {
    return [...extensions]
  },
}
