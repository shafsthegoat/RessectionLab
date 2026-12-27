// The stamp a button's command carries: when its press began.
import test from 'node:test';
import assert from 'node:assert/strict';
import {pressCapture,pressStamp} from '../src/press-stamp.ts';

test('a button activation is stamped when its press began, not when the click completed it',()=>{
  const button=()=>{const self={contains:other=>other===self.label,label:{},closest:()=>self};return self;};
  const a=button(),b=button(),click=(on,at)=>pressStamp({currentTarget:on,timeStamp:at});
  pressCapture.onPointerDownCapture({target:a,timeStamp:5,button:0});
  pressCapture.onPointerOutCapture({target:a,relatedTarget:a.label,timeStamp:6});
  assert.equal(click(a,100),5,'pointer: the press, also when it crosses its own label');
  assert.equal(click(a,130),130,'a click with no press of its own keeps its stamp');
  pressCapture.onPointerDownCapture({target:a,timeStamp:200,button:0});
  pressCapture.onPointerOutCapture({target:a,relatedTarget:b,timeStamp:201});
  assert.equal(click(a,300),300,'a press dragged off the button is abandoned');
  pressCapture.onKeyDownCapture({target:b,timeStamp:400,key:' ',repeat:false});
  pressCapture.onKeyDownCapture({target:b,timeStamp:420,key:' ',repeat:true});
  assert.equal(click(b,480),400,'Space clicks on release: the key press');
  pressCapture.onPointerDownCapture({target:b,timeStamp:500,button:0});
  assert.equal(click(a,600),600,'another button\'s press is not borrowed');
});
