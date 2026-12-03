import os
from api.index import predict_image

os.environ['DEEPFAKE_ENABLE_EXPERIMENTAL_MODEL'] = '1'

real_path = os.path.join('static', 'gallery', 'real', 'person1_real.jpg')
fake_path = os.path.join('static', 'gallery', 'fake', 'deepfake1.jpg')

print('REAL', predict_image(real_path))
print('FAKE', predict_image(fake_path))
