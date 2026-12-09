import { CanActivate, ExecutionContext, Injectable, SetMetadata, UnauthorizedException, ForbiddenException } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { Reflector } from '@nestjs/core';
import * as bcrypt from 'bcryptjs';
import { PrismaService } from '../prisma.service';
import {
  Controller,
  Post,
  Body,
  BadRequestException
} from '@nestjs/common';
import { IsEmail, IsNotEmpty } from 'class-validator';

export const ROLES_KEY='roles';
export const Roles=(...roles:string[])=>SetMetadata(ROLES_KEY,roles);
@Injectable()
export class JwtAuthGuard implements CanActivate {
 constructor(private jwt:JwtService){}
 async canActivate(ctx:ExecutionContext){const req=ctx.switchToHttp().getRequest();const header=req.headers.authorization as string|undefined;if(!header?.startsWith('Bearer '))throw new UnauthorizedException('Bearer token required');try{req.user=await this.jwt.verifyAsync(header.slice(7));return true;}catch{throw new UnauthorizedException('Invalid or expired token');}}
}
@Injectable()
export class RolesGuard implements CanActivate {
 constructor(private reflector:Reflector){}
 canActivate(ctx:ExecutionContext){const roles=this.reflector.getAllAndOverride<string[]>(ROLES_KEY,[ctx.getHandler(),ctx.getClass()]);if(!roles?.length)return true;const req=ctx.switchToHttp().getRequest();if(!req.user||!roles.includes(req.user.role))throw new ForbiddenException('Insufficient role');return true;}
}
export class LoginDto {
  @IsEmail()
  email: string;

  @IsNotEmpty()
  password: string;
}
@Controller('auth')

@Controller('auth')
export class AuthController {
  constructor(
    private db: PrismaService,
    private jwt: JwtService
  ) {}

  @Post('login')
  async login(@Body() body: LoginDto) {
    console.log('Login request body:', body);
    console.log('Content-Type:', body);
    
    // Validate request payload
    if (!body?.email || !body?.password) {
      throw new BadRequestException(
        'Email and password are required'
      );
    }

    const email = body.email.trim().toLowerCase();

    const user = await this.db.user.findUnique({
      where: { email }
    });

    if (
      !user ||
      !(await bcrypt.compare(body.password, user.passwordHash))
    ) {
      throw new UnauthorizedException(
        'Invalid email or password'
      );
    }

    const payload = {
      sub: user.id,
      email: user.email,
      name: user.name,
      role: user.role
    };

    return {
      accessToken: await this.jwt.signAsync(payload),
      user: {
        id: user.id,
        name: user.name,
        email: user.email,
        role: user.role
      }
    };
  }
}

