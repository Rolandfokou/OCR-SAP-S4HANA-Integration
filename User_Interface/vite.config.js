import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'path'

// https://vitejs.dev/config/
export default defineConfig({
    plugins: [react()],
    build: {
        lib: {
            entry: resolve('library.jsx'),
            name: 'OCRComponent',
            fileName: 'ocr-component',
        },
    },
})