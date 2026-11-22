import { useEffect, useMemo } from 'react'
import * as THREE from 'three'
import { useFrame, useThree } from '@react-three/fiber'
import { BloomEffect, EffectComposer, EffectPass, RenderPass } from 'postprocessing'

/**
 * Neon glow via vanilla `postprocessing` (the @react-three/postprocessing React wrapper
 * needs R3F 9 / React 19, so it was removed from package.json).
 * Mounting this component takes over rendering (useFrame priority 1);
 * unmounting hands it back to R3F.
 */
export function Bloom({ intensity = 0.85 }: { intensity?: number }) {
  const { gl, scene, camera, size } = useThree()

  const composer = useMemo(() => {
    const c = new EffectComposer(gl, { frameBufferType: THREE.HalfFloatType })
    c.addPass(new RenderPass(scene, camera))
    c.addPass(new EffectPass(camera, new BloomEffect({
      intensity, luminanceThreshold: 0.55, luminanceSmoothing: 0.25, mipmapBlur: true, radius: 0.7,
    })))
    return c
  }, [gl, scene, camera, intensity])

  useEffect(() => { composer.setSize(size.width, size.height) }, [composer, size.width, size.height])
  useEffect(() => () => composer.dispose(), [composer])

  useFrame((_, dt) => { composer.render(dt) }, 1)
  return null
}
