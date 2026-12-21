/**
 * Hindi text, keyed by the English text in the code. One file per area so they can be edited separately.
 * A key missing here simply shows in English.
 */
import common from './common'
import practice from './practice'
import focus from './focus'
import followups from './followups'
import help from './help'
import report from './report'
import studentHome from './student-home'
import tests from './tests'

const HI: Record<string, string> = { ...common, ...studentHome, ...tests, ...practice, ...report, ...help, ...focus, ...followups }
export default HI
