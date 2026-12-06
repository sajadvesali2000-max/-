
import os
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI()

html_content = """
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <title>دنیای ماینکرفتی من</title>
    <style>
        body { margin: 0; overflow: hidden; background-color: #87CEEB; }
        canvas { display: block; }
        #info {
            position: absolute; top: 10px; width: 100%; text-align: center;
            color: white; font-family: sans-serif; font-size: 20px;
            text-shadow: 2px 2px 4px #000; pointer-events: none;
        }
    </style>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
</head>
<body>
    <div id="info">برای چرخش موس را نگه دارید | برای زوم از اسکرول استفاده کنید</div>
    <script>
        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0x87CEEB);
        scene.fog = new THREE.Fog(0x87CEEB, 10, 50);

        const camera = new THREE.PerspectiveCamera(75, window.innerWidth / window.innerHeight, 0.1, 1000);
        camera.position.set(0, 10, 20);

        const renderer = new THREE.WebGLRenderer({ antialias: true });
        renderer.setSize(window.innerWidth, window.innerHeight);
        document.body.appendChild(renderer.domElement);

        const ambientLight = new THREE.AmbientLight(0xffffff, 0.6);
        scene.add(ambientLight);
        const dirLight = new THREE.DirectionalLight(0xffffff, 0.6);
        dirLight.position.set(10, 20, 10);
        scene.add(dirLight);

        const groundGeometry = new THREE.PlaneGeometry(100, 100);
        const groundMaterial = new THREE.MeshLambertMaterial({ color: 0x228B22 });
        const ground = new THREE.Mesh(groundGeometry, groundMaterial);
        ground.rotation.x = -Math.PI / 2;
        scene.add(ground);

        const blockSize = 2;
        function createBlock(x, y, z, isTopBlock) {
            const geometry = new THREE.BoxGeometry(blockSize, blockSize, blockSize);
            let color = isTopBlock ? 0x32CD32 : 0x8B4513;
            const material = new THREE.MeshLambertMaterial({ color: color });
            const cube = new THREE.Mesh(geometry, material);
            cube.position.set(x, y, z);
            scene.add(cube);
        }

        for (let x = -4; x <= 4; x += blockSize) {
            for (let z = -4; z <= 4; z += blockSize) {
                createBlock(x, blockSize/2, z, true);
            }
        }
        for (let x = -2; x <= 2; x += blockSize) {
            for (let z = -2; z <= 2; z += blockSize) {
                createBlock(x, blockSize*1.5, z, false);
            }
        }
        createBlock(0, blockSize*2.5, 0, false);
        createBlock(0, blockSize*3.5, 0, true);

        let isDragging = false;
        let previousMousePosition = { x: 0, y: 0 };

        renderer.domElement.addEventListener('mousedown', () => { isDragging = true; });
        renderer.domElement.addEventListener('mousemove', (e) => {
            if (isDragging) {
                const deltaMove = {
                    x: e.offsetX - previousMousePosition.x,
                    y: e.offsetY - previousMousePosition.y
                };
                const target = new THREE.Vector3(0, 0, 0);
                const radius = camera.position.length();
                let theta = Math.atan2(camera.position.x, camera.position.z);
                let phi = Math.acos(camera.position.y / radius);
                theta -= deltaMove.x * 0.01;
                phi -= deltaMove.y * 0.01;
                phi = Math.max(0.1, Math.min(Math.PI / 2, phi));
                camera.position.x = radius * Math.sin(phi) * Math.sin(theta);
                camera.position.y = radius * Math.cos(phi);
                camera.position.z = radius * Math.sin(phi) * Math.cos(theta);
                camera.lookAt(target);
            }
            previousMousePosition = { x: e.offsetX, y: e.offsetY };
        });
        renderer.domElement.addEventListener('mouseup', () => { isDragging = false; });
        
        renderer.domElement.addEventListener('wheel', (e) => {
            const zoomAmount = e.deltaY * 0.01;
            const target = new THREE.Vector3(0, 0, 0);
            const direction = new THREE.Vector3().subVectors(camera.position, target).normalize();
            camera.position.addScaledVector(direction, zoomAmount);
            camera.lookAt(target);
        });

        function animate() {
            requestAnimationFrame(animate);
            renderer.render(scene, camera);
        }
        animate();

        window.addEventListener('resize', () => {
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        });
    </script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
async def read_root():
    return html_content

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
