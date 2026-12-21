import { clsx, type ClassValue } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'

// Knows the app's own shadow names, so a className passed to a component reliably overrides its defaults.
const merge = extendTailwindMerge({ extend: { theme: { shadow: ['card', 'raised', 'pop'] } } })

/** Joins class names like clsx; when two classes set the same thing, the later one wins. */
export const cn = (...inputs: ClassValue[]) => merge(clsx(inputs))
