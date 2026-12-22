"""NeuralTech: 5 s of slowly rotating 3D text. 1280x720, 24 fps, Cycles on CPU.

Run with Blender:
    blender -b --factory-startup -P render.py -- --out out/frames
or with Blender's Python module (pip install bpy):
    python render.py --out out/frames

Then join the frames:
    ffmpeg -framerate 24 -start_number 1 -i out/frames/%04d.png \
        -c:v libx264 -crf 18 -pix_fmt yuv420p -movflags +faststart neuraltech.mp4

Pass --start N --end N to render part of the clip (one frame for a quick still, or
halves in parallel processes with --threads to share the cores).
"""
import argparse
import math
import os
import sys

import bpy
from mathutils import Vector

TEXT = "NeuralTech"
FPS = 24
FRAMES = 5 * FPS
SWEEP = 40  # degrees either side of front-on, so the word never reads backwards


def parse_args():
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = [] if bpy.app.binary_path else sys.argv[1:]
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/frames")
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int, default=FRAMES)
    p.add_argument("--threads", type=int, default=0, help="0 uses every core")
    return p.parse_args(argv)


def material(name, color, metallic, roughness, specular=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = specular
    return mat


def add(name, data, location=(0, 0, 0)):
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def area_light(name, location, energy, color, size, target=(0, 0, 0.6), only=None):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy = energy
    data.color = color
    light = add(name, data, location)
    aim(light, target)
    if only:
        light.light_linking.receiver_collection = only


def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    curve = bpy.data.curves.new(TEXT, "FONT")
    curve.body = TEXT
    curve.align_x = "CENTER"
    curve.size = 1.5
    curve.extrude = 0.17
    curve.bevel_depth = 0.022
    curve.bevel_resolution = 3
    curve.space_character = 1.06
    curve.materials.append(material("Brushed metal", (0.72, 0.78, 0.88), 0.75, 0.3))
    text = add(TEXT, curve)
    text.rotation_euler.x = math.pi / 2  # stand upright, facing the camera at -Y

    # One key per frame gives a constant speed without touching interpolation settings.
    for f in range(1, FRAMES + 1):
        t = (f - 1) / (FRAMES - 1)
        text.rotation_euler.z = math.radians(-SWEEP + 2 * SWEEP * t)
        text.keyframe_insert("rotation_euler", index=2, frame=f)

    floor = bpy.data.meshes.new("Floor")
    s = 60
    floor.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    floor.materials.append(material("Floor", (0.004, 0.005, 0.008), 0.0, 0.25, 0.4))
    add("Floor", floor, (0, 0, -0.06))

    # The wide softbox behind the camera is what the flat letter faces reflect.
    area_light("Softbox", (0, -15, 6), 1300, (0.9, 0.95, 1.0), (12, 4))
    area_light("Key", (-6, -7, 5), 700, (1.0, 0.93, 0.85), (4, 2))
    # Rims light the text alone; otherwise their glare washes out the dark floor.
    rim_only = bpy.data.collections.new("Rim receivers")
    rim_only.objects.link(text)
    area_light("Rim blue", (5, 5, 4), 900, (0.15, 0.45, 1.0), (4, 1.5), only=rim_only)
    area_light("Rim violet", (-5, 5, 3.5), 800, (0.65, 0.2, 1.0), (4, 1.5), only=rim_only)

    world = bpy.data.worlds.new("Dark")
    world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    bg.inputs["Color"].default_value = (0.0008, 0.001, 0.002, 1)
    scene.world = world

    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 50
    cam = add("Camera", cam_data, (0, -13, 1.9))
    aim(cam, (0, 0, 0.55))
    scene.camera = cam
    return scene


def main():
    args = parse_args()
    scene = build_scene()
    scene.frame_start, scene.frame_end = args.start, args.end

    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1280, 720, 100
    r.fps = FPS
    r.use_persistent_data = True
    if args.threads:
        r.threads_mode, r.threads = "FIXED", args.threads
    r.image_settings.file_format = "PNG"
    r.filepath = os.path.join(os.path.abspath(args.out), "####")

    c = scene.cycles
    c.device = "CPU"
    c.samples = args.samples
    c.use_adaptive_sampling = True
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_quality = "BALANCED"
    c.max_bounces = 4
    c.sample_clamp_indirect = 2
    scene.view_settings.view_transform = "AgX"

    bpy.ops.render.render(animation=True)


main()
