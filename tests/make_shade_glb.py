"""A box GLB with every other triangle wound the wrong way, no normals, no material, wood vertex colours.
Usage: make_shade_glb.py <out.glb>"""
import json
import struct
import sys

def box_triangles(n=4):
    """Unit box around the origin, each face an n*n grid, wound outward; every other triangle reversed."""
    tris=[]
    for axis in range(3):
        for sign in (-1.,1.):
            for i in range(n):
                for j in range(n):
                    a0,a1,b0,b1=[-.5+v/n for v in (i,i+1,j,j+1)]
                    u,v=(axis+1)%3,(axis+2)%3
                    def p(x,y):
                        out=[0.,0.,0.];out[axis]=sign*.5;out[u],out[v]=x,y;return out
                    quad=[p(a0,b0),p(a1,b0),p(a1,b1),p(a0,b1)]
                    for tri in ((quad[0],quad[1],quad[2]),(quad[0],quad[2],quad[3])):
                        tris.append(list(tri) if sign>0 else [tri[0],tri[2],tri[1]])
    return [t if k%2 else [t[0],t[2],t[1]] for k,t in enumerate(tris)]

def glb():
    points=[p for t in box_triangles() for p in t]
    positions=b''.join(struct.pack('<fff',*p) for p in points)
    colours=bytes([171,140,89,255])*len(points)
    binary=positions+colours
    gltf={'asset':{'version':'2.0'},'scene':0,'scenes':[{'nodes':[0]}],'nodes':[{'mesh':0}],
          'meshes':[{'primitives':[{'attributes':{'POSITION':0,'COLOR_0':1}}]}],
          'buffers':[{'byteLength':len(binary)}],
          'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':len(positions)},{'buffer':0,'byteOffset':len(positions),'byteLength':len(colours)}],
          'accessors':[{'bufferView':0,'componentType':5126,'count':len(points),'type':'VEC3','min':[-.5,-.5,-.5],'max':[.5,.5,.5]},
                       {'bufferView':1,'componentType':5121,'normalized':True,'count':len(points),'type':'VEC4'}]}
    head=json.dumps(gltf,separators=(',',':')).encode();head+=b' '*((4-len(head)%4)%4);binary+=b'\0'*((4-len(binary)%4)%4)
    return b'glTF'+struct.pack('<II',2,12+8+len(head)+8+len(binary))+struct.pack('<I4s',len(head),b'JSON')+head+struct.pack('<I4s',len(binary),b'BIN\0')+binary

if __name__=='__main__':
    with open(sys.argv[1],'wb') as f: f.write(glb())
