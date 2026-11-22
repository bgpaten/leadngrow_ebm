'use client'

import { extend } from '@react-three/fiber'
import { shaderMaterial } from '@react-three/drei'
import * as THREE from 'three'

export const HologramMaterial = shaderMaterial(
  {
    uTime: 0,
    uColor: new THREE.Color(0x22d3ee),
    uIntensity: 1.0,
    uScanSpeed: 3.0,
    uScanDensity: 80.0,
    uFresnelPower: 2.0,
    uOpacity: 0.6,
  },
  /* glsl */`
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vWorldPos;
    void main() {
      vUv = uv;
      vNormal = normalize(normalMatrix * normal);
      vec4 worldPos = modelMatrix * vec4(position, 1.0);
      vWorldPos = worldPos.xyz;
      gl_Position = projectionMatrix * viewMatrix * worldPos;
    }
  `,
  /* glsl */`
    uniform float uTime;
    uniform vec3 uColor;
    uniform float uIntensity;
    uniform float uScanSpeed;
    uniform float uScanDensity;
    uniform float uFresnelPower;
    uniform float uOpacity;
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vWorldPos;

    void main() {
      // Scanline effect
      float scan = 0.3 + 0.7 * sin(vUv.y * uScanDensity + uTime * uScanSpeed);
      // Fresnel edge glow
      vec3 viewDir = normalize(cameraPosition - vWorldPos);
      float fres = pow(1.0 - dot(vNormal, viewDir), uFresnelPower);
      // Pulsing glow
      float pulse = 0.8 + 0.2 * sin(uTime * 2.5);
      vec3 color = uColor * scan * pulse * uIntensity;
      float alpha = (0.15 + fres * 0.5 + scan * 0.2) * uOpacity;
      // Additive blending will be handled by material settings
      gl_FragColor = vec4(color, alpha);
    }
  `
)

declare module '@react-three/fiber' {
  interface ThreeElements {
    hologramMaterial: typeof HologramMaterial
  }
}