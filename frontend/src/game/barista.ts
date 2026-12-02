import { create } from 'zustand'

/**
 * The café robot barista: which agents on the bar stools already got their drink, and what colour it is. Purely
 * visual — an agent sits at the counter until the robot has brewed and handed over a glass; the glass then stands on
 * the counter and the agent only picks it up to take a sip.
 */

/** Drinks on the menu: liquid colours (coffee, latte, matcha, strawberry, orange, taro, blue soda, lemon tea). */
export const DRINK_COLORS = ['#5b3417', '#c8a27a', '#6aa84f', '#f06292', '#ff9f1a', '#9b72cf', '#29b6f6', '#e8c547']

export const sipping = (t: number) => Math.sin(t * 0.9) > 0.55     // shared rhythm: figure arm + glass on the counter

interface BaristaState {
  served: Record<string, string>                 // agentId -> drink colour
  serve: (agentId: string, color: string) => void
  forget: (agentIds: string[]) => void
}

export const useBarista = create<BaristaState>(set => ({
  served: {},
  serve: (id, color) => set(s => ({ served: { ...s.served, [id]: color } })),
  forget: ids => set(s => {
    const served = { ...s.served }
    for (const id of ids) delete served[id]
    return { served }
  }),
}))
